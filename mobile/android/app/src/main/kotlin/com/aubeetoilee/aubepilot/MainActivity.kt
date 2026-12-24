package com.aubeetoilee.aubepilot

import android.app.DownloadManager
import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.webkit.CookieManager
import android.webkit.URLUtil
import android.widget.Toast
import androidx.core.content.FileProvider
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import io.flutter.plugins.webviewflutter.WebViewFlutterAndroidExternalApi
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import kotlin.concurrent.thread

/**
 * Persistance de la connexion entre deux lancements de l'app.
 *
 * Le CookieManager d'Android n'ecrit ses cookies sur disque que par
 * intermittence : si le systeme tue l'app avant cette ecriture, le cookie de
 * session disparait et l'utilisateur doit se reconnecter a chaque lancement.
 * Ce canal natif :
 *  - force l'ecriture disque (flush) apres chaque page et a la mise en pause ;
 *  - garde une copie du cookie de session dans les SharedPreferences et le
 *    reinjecte au demarrage si la WebView l'a perdu.
 * Necessairement natif : le cookie est HttpOnly, donc invisible depuis le
 * JavaScript de la page ; seul le CookieManager natif peut le lire.
 */
class MainActivity : FlutterActivity() {
    private val channelName = "aubepilot/session"
    private val siteUrl = "https://pilot.aubeetoilee.com"
    private val cookieName = "aubepilot_sid"
    private val prefsName = "aubepilot_session"

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        val channel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, channelName)
        channel.setMethodCallHandler { call, result ->
                when (call.method) {
                    "persistSession" -> result.success(persistSession())
                    "restoreSession" -> result.success(restoreSession())
                    "attachDownloads" -> result.success(
                        attachDownloads(flutterEngine, channel, (call.arguments as Number).toLong()),
                    )
                    else -> result.notImplemented()
                }
            }
    }

    private fun currentSid(): String? {
        val cookies = CookieManager.getInstance().getCookie(siteUrl) ?: return null
        return cookies.split(';')
            .map { it.trim() }
            .firstOrNull { it.startsWith("$cookieName=") }
            ?.substringAfter('=')
            ?.takeIf { it.isNotEmpty() }
    }

    /** Copie le cookie de session dans les prefs (ou l'efface apres une
     *  deconnexion, pour ne pas ressusciter une session revoquee), puis flush. */
    private fun persistSession(): Boolean {
        val sid = currentSid()
        val prefs = getSharedPreferences(prefsName, MODE_PRIVATE)
        if (sid != null) {
            prefs.edit().putString(cookieName, sid).apply()
        } else {
            prefs.edit().remove(cookieName).apply()
        }
        CookieManager.getInstance().flush()
        return sid != null
    }

    /** Reinjecte le cookie sauvegarde si la WebView l'a perdu.
     *  A appeler AVANT le chargement de la premiere page. */
    private fun restoreSession(): Boolean {
        if (currentSid() != null) return true
        val saved = getSharedPreferences(prefsName, MODE_PRIVATE)
            .getString(cookieName, null) ?: return false
        val manager = CookieManager.getInstance()
        manager.setCookie(
            siteUrl,
            "$cookieName=$saved; Path=/; Max-Age=2592000; Secure; HttpOnly; SameSite=Lax",
        )
        manager.flush()
        return true
    }

    /**
     * Fichiers que la WebView ne sait pas afficher (devis PDF, livrables, pieces
     * jointes, export de donnees). Ils exigent la session : les confier au
     * navigateur menait a la page de connexion, et les laisser a la WebView ne
     * faisait rien. Les documents a lire s'ouvrent dans le lecteur du telephone,
     * les autres vont dans Telechargements.
     */
    private fun attachDownloads(engine: FlutterEngine, channel: MethodChannel, id: Long): Boolean {
        val web = WebViewFlutterAndroidExternalApi.getWebView(engine, id) ?: return false
        web.setDownloadListener { url, agent, disposition, mime, length ->
            channel.invokeMethod("fileHandled", null)
            val uri = Uri.parse(url)
            // Le cookie ne part que vers notre site.
            if (uri.scheme != "https" || uri.host != Uri.parse(siteUrl).host) {
                if (uri.scheme == "https") start(Intent(Intent.ACTION_VIEW, uri))
                return@setDownloadListener
            }
            val name = URLUtil.guessFileName(url, disposition, mime)
            val readable = mime == "application/pdf" || mime?.startsWith("image/") == true
            if (readable && length < 40_000_000) {
                openFile(url, agent, name, mime!!)
            } else {
                saveFile(url, agent, name, mime)
            }
        }
        return true
    }

    private fun start(intent: Intent): Boolean = try {
        startActivity(intent)
        true
    } catch (_: ActivityNotFoundException) {
        false
    }

    private fun openFile(url: String, agent: String?, name: String, mime: String) {
        val cookies = CookieManager.getInstance().getCookie(siteUrl)
        thread {
            val file = try {
                val dir = File(cacheDir, "documents")
                dir.deleteRecursively() // un seul document garde a la fois
                dir.mkdirs()
                val target = File(dir, File(name).name)
                val link = URL(url).openConnection() as HttpURLConnection
                link.instanceFollowRedirects = false
                link.connectTimeout = 15_000
                link.readTimeout = 30_000
                if (cookies != null) link.setRequestProperty("Cookie", cookies)
                if (agent != null) link.setRequestProperty("User-Agent", agent)
                try {
                    if (link.responseCode != 200) throw java.io.IOException("HTTP ${link.responseCode}")
                    link.inputStream.use { input -> target.outputStream().use { input.copyTo(it) } }
                } finally {
                    link.disconnect()
                }
                target
            } catch (_: java.io.IOException) {
                null
            }
            runOnUiThread {
                val opened = file != null && !isFinishing && start(
                    Intent(Intent.ACTION_VIEW)
                        .setDataAndType(FileProvider.getUriForFile(this, "$packageName.documents", file), mime)
                        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION),
                )
                // Pas de lecteur, ou lecture ratee : le systeme telecharge et reessaie.
                if (!opened && !isFinishing) saveFile(url, agent, name, mime)
            }
        }
    }

    private fun saveFile(url: String, agent: String?, name: String, mime: String?) {
        val request = DownloadManager.Request(Uri.parse(url))
            .setTitle(name)
            .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
        if (mime != null) request.setMimeType(mime)
        if (agent != null) request.addRequestHeader("User-Agent", agent)
        CookieManager.getInstance().getCookie(siteUrl)?.let { request.addRequestHeader("Cookie", it) }
        if (Build.VERSION.SDK_INT >= 29) {
            request.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name)
        } else { // avant Android 10, le dossier commun demanderait une permission
            request.setDestinationInExternalFilesDir(this, Environment.DIRECTORY_DOWNLOADS, name)
        }
        (getSystemService(DOWNLOAD_SERVICE) as DownloadManager).enqueue(request)
        Toast.makeText(this, "\u2B07 $name", Toast.LENGTH_LONG).show()
    }

    override fun onPause() {
        // Filet de securite : ecrit les cookies sur disque des que l'app passe
        // en arriere-plan, avant que le systeme puisse tuer le processus.
        CookieManager.getInstance().flush()
        super.onPause()
    }
}
