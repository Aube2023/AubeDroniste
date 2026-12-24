// AubePilot mobile — vraie app hybride connectee a pilot.aubeetoilee.com.
//
// Ce qui en fait une vraie app (et pas un simple site dans un cadre) :
//  - barre de navigation NATIVE en bas (Accueil / Missions / Pilotes /
//    Messages / Espace), dans la langue du site
//  - le header et le footer du site sont masques dans l'app : seul le
//    contenu utile s'affiche, la navigation se fait par les onglets natifs
//  - re-toucher l'onglet actif recharge la page (equivalent du « rafraichir »)
//  - ecran hors-ligne natif avec bouton Reessayer
//  - liens externes / mailto / tel ouverts dans l'app adequate
//  - PDF, livrables et pieces jointes ouverts ou enregistres avec la session
//    (MainActivity.kt) : le navigateur, lui, demandait de se reconnecter
//  - upload de fichiers (brevet, logo, avatar) via le selecteur natif
//  - deep links : les liens pilot.aubeetoilee.com ouvrent l'app sur la bonne page
//  - alert() / confirm() / prompt() de la page en boites natives
//  - splash de premier chargement aux couleurs de la marque
//
// Meme code pour Android et iOS ; les ecarts propres a WKWebView (agent,
// geste de retour, PDF, erreurs d'annulation) sont signales sur place.
import 'dart:async';
import 'dart:convert';
import 'dart:io' show Directory, File, Platform;

import 'package:app_links/app_links.dart';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/foundation.dart' show kDebugMode;
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:url_launcher/url_launcher.dart';
import 'package:webview_flutter/webview_flutter.dart';
import 'package:webview_flutter_android/webview_flutter_android.dart';
import 'package:webview_flutter_wkwebview/webview_flutter_wkwebview.dart';

const String kSiteUrl = 'https://pilot.aubeetoilee.com';
const String kSiteHost = 'pilot.aubeetoilee.com';

/// Version annoncee dans l'agent (`AubePilotMobile/<version>`) : la garder
/// alignee sur pubspec.yaml.
const String kAppVersion = '1.7.0';

/// Canal natif (MainActivity.kt, AppDelegate.swift) : garde la session entre
/// deux lancements. Le cookie de session est HttpOnly (invisible du JS) et la
/// WebView peut le perdre (ecriture disque intermittente sur Android, cookie
/// de session navigateur efface a la fermeture sur iOS) — le natif le
/// sauvegarde et le reinjecte au demarrage si la WebView l'a perdu.
const MethodChannel kSessionChannel = MethodChannel('aubepilot/session');

// Palette du site (static/css/style.css) — theme clair.
const Color kInk = Color(0xFF14161F); // noir franc
const Color kIndigo = Color(0xFF4257B2); // accent indigo
const Color kPaper = Color(0xFFFFFFFF);
// Marque (static/brand) : epingle navy et point ciel.
const Color kBrandNavy = Color(0xFF082744);
const Color kBrandSky = Color(0xFF2F9BDB);

/// Onglets natifs en bas de l'app. Chaque onglet pointe vers une page du
/// site ; le header/footer web etant masques, c'est LA navigation de l'app.
class AppTab {
  const AppTab(this.label, this.icon, this.activeIcon, this.path);
  final String label;
  final IconData icon;
  final IconData activeIcon;
  final String path;
}

/// Libelles de depart ; le site envoie ensuite les siens, dans sa langue.
const List<AppTab> kTabs = [
  AppTab('Accueil', Icons.home_outlined, Icons.home_rounded, '/'),
  AppTab('Missions', Icons.flag_outlined, Icons.flag_rounded, '/missions'),
  AppTab('Pilotes', Icons.groups_outlined, Icons.groups_rounded, '/pilotes'),
  AppTab('Messages', Icons.chat_bubble_outline_rounded,
      Icons.chat_bubble_rounded, '/messages'),
  AppTab('Espace', Icons.person_outline_rounded, Icons.person_rounded,
      '/espace'),
];

/// Ce que la page annonce a l'application (base.html, bloc app-cfg) des
/// qu'elle est lisible : onglets traduits, messages non lus, theme, textes.
class SiteConfig {
  const SiteConfig({
    required this.labels,
    required this.paths,
    this.unread = 0,
    this.dark = false,
    this.cancel,
    this.offlineTitle,
    this.offlineText,
    this.retry,
  });

  final List<String> labels;
  final List<String> paths;
  final int unread;
  final bool dark;
  final String? cancel;
  final String? offlineTitle;
  final String? offlineText;
  final String? retry;

  /// null si le message n'a pas la forme attendue : le canal est visible de
  /// toute page affichee (Stripe compris), rien n'est cru sur parole. Les
  /// chemins restent des chemins du site. Fonction PURE (testable).
  static SiteConfig? parse(String message) {
    try {
      final m = jsonDecode(message) as Map<String, dynamic>;
      final tabs = (m['tabs'] as List).cast<Map<String, dynamic>>();
      final paths = [for (final t in tabs) t['path'] as String];
      final labels = [for (final t in tabs) t['label'] as String];
      if (tabs.length != kTabs.length ||
          labels.any((l) => l.trim().isEmpty) ||
          paths.any((p) => !p.startsWith('/') || p.startsWith('//'))) {
        return null;
      }
      return SiteConfig(
        labels: labels,
        paths: paths,
        unread: (m['unread'] as num?)?.toInt() ?? 0,
        dark: m['theme'] == 'dark',
        cancel: m['cancel'] as String?,
        offlineTitle: m['offline_title'] as String?,
        offlineText: m['offline_text'] as String?,
        retry: m['retry'] as String?,
      );
    } catch (_) {
      return null;
    }
  }
}

/// Filet pour une page servie sans le mode app (vieux cache) : le site
/// s'occupe du reste (html.in-app dans style.css).
const String kAppModeJs = '''
(function () {
  if (document.documentElement.classList.contains('in-app') ||
      document.getElementById('aubepilot-app-css')) return;
  var s = document.createElement('style');
  s.id = 'aubepilot-app-css';
  s.textContent =
      'footer.footer{display:none !important}'
    // Barre d'onglets web du site (≤760px) : la notre est native, sinon
    // deux menus en bas. Le serveur ne la sert deja plus a cet agent
    // (html.in-app), ceci couvre une page en cache.
    + '.mobile-tabs{display:none !important}'
    + '.page{padding-bottom:24px !important}'
    + '.topnav > a,.topnav form,.zone-pill{display:none !important}'
    + 'header.topbar{padding-top:6px;padding-bottom:6px}'
    + 'body{padding-bottom:12px}';
  document.documentElement.appendChild(s);
})();
''';

/// Index de l'onglet natif correspondant a un chemin d'URL, ou null si aucun
/// onglet ne doit changer (page transverse, ex /cgu). Fonction PURE (testable).
int? tabIndexForPath(String path) {
  // /en/missions, /zh-hant/pilotes : meme onglet que la page francaise.
  path = path.replaceFirst(RegExp(r'^/[a-z]{2}(-[a-z]{4})?(?=/|$)'), '');
  if (path.isEmpty) path = '/';
  for (var i = kTabs.length - 1; i >= 0; i--) {
    final p = kTabs[i].path;
    if (p == '/' ? path == '/' : path == p || path.startsWith('$p/')) {
      return i;
    }
  }
  // Espaces authentifies / parcours -> onglet "Espace".
  if (path.startsWith('/connexion') ||
      path.startsWith('/inscription') ||
      path.startsWith('/reservations') ||
      path.startsWith('/profil')) {
    return kTabs.length - 1;
  }
  return null;
}

/// Selecteur a ouvrir pour l'attribut accept d'un champ de fichier. Un champ
/// qui accepte AUSSI des documents (messages, livrables : « image/*,.pdf »)
/// ouvre tous les fichiers ; avant, il n'offrait que la galerie et un PDF ne
/// pouvait pas etre joint. Fonction PURE (testable).
FileType fileTypeFor(List<String> accept) {
  final types = accept
      .expand((t) => t.split(','))
      .map((t) => t.trim().toLowerCase())
      .where((t) => t.isNotEmpty)
      .toList();
  bool image(String t) =>
      t.startsWith('image/') ||
      const {'.png', '.jpg', '.jpeg', '.webp', '.heic', '.heif', '.gif'}
          .contains(t);
  bool video(String t) =>
      t.startsWith('video/') || const {'.mp4', '.mov', '.m4v'}.contains(t);
  if (types.isEmpty) return FileType.any;
  if (types.every(image)) return FileType.image;
  if (types.every((t) => image(t) || video(t))) return FileType.media;
  return FileType.any;
}

/// Decide si une URL doit s'ouvrir HORS WebView (app externe / navigateur) :
/// schemes non-web (mailto/tel) et domaines tiers (hors site et hors Stripe).
/// Les fichiers du site restent ici : sur Android, le natif les telecharge
/// avec la session (MainActivity.kt) ; sur iOS ([ios]) la WebView les affiche,
/// sauf les telechargements (/download) qui sortent. Fonction PURE (testable).
bool shouldOpenExternally(Uri uri, {bool ios = false}) {
  if (uri.scheme != 'http' && uri.scheme != 'https') return true;
  final h = uri.host;
  // Egalite stricte ou vrai sous-domaine : un simple endsWith('stripe.com')
  // laisserait entrer evilstripe.com dans la WebView.
  bool isDomain(String host, String domain) =>
      host == domain || host.endsWith('.$domain');
  final isPayment = isDomain(h, 'stripe.com') || isDomain(h, 'stripe.network');
  if (h != kSiteHost && !isPayment) return true;
  return ios && uri.path.toLowerCase().endsWith('/download');
}

/// Erreurs de chargement qui ne sont PAS une panne de reseau : WKWebView
/// signale -999 (NSURLErrorCancelled) quand une navigation en remplace une
/// autre (onglet touche pendant un chargement, lien touche deux fois) et 102
/// (WebKitErrorFrameLoadInterruptedByPolicyChange) quand une reponse ne
/// s'affiche pas. Sans ce filtre, l'ecran hors-ligne surgirait a tort. Les
/// codes Android (ERROR_*, de -1 a -16) ne se chevauchent pas. Fonction PURE.
bool isIgnorableLoadError(int errorCode) =>
    errorCode == -999 || errorCode == 102;

/// Agent annonce au site. Le serveur y cherche « AubePilotMobile » (app._in_app)
/// pour retirer sa barre d'onglets et son pied de page. Sur iOS on l'ajoute a
/// l'agent Safari de la WebView (Stripe et les autres pages tierces gardent un
/// navigateur reconnu) ; Android garde l'agent court des versions precedentes.
/// Fonction PURE (testable).
String appUserAgent({required bool ios, String? webViewAgent}) {
  final mark = 'AubePilotMobile/$kAppVersion (${ios ? 'iOS' : 'Android'})';
  final base = (webViewAgent ?? '').trim();
  return ios && base.isNotEmpty ? '$base $mark' : mark;
}

/// Boite native pour alert() (OK seul) et confirm() (Annuler / OK) de la
/// page. Toucher hors de la boite ou le bouton retour vaut Annuler.
Future<bool> showJsDialog(BuildContext context, String message,
    {bool cancellable = true, String cancelLabel = 'Annuler'}) async {
  final ok = await showDialog<bool>(
    context: context,
    builder: (ctx) => AlertDialog(
      content: SingleChildScrollView(child: Text(message)),
      actions: [
        if (cancellable)
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: Text(cancelLabel),
          ),
        FilledButton(
          onPressed: () => Navigator.pop(ctx, true),
          child: const Text('OK'),
        ),
      ],
    ),
  );
  return ok ?? false;
}

/// Boite native pour prompt() : le site s'en sert pour montrer un texte a
/// copier a la main quand la copie automatique echoue.
Future<String> showJsPrompt(
    BuildContext context, String message, String? defaultText,
    {String cancelLabel = 'Annuler'}) async {
  var text = defaultText ?? '';
  final value = await showDialog<String>(
    context: context,
    builder: (ctx) => AlertDialog(
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (message.isNotEmpty) Text(message),
          TextFormField(
            initialValue: text,
            autofocus: true,
            onChanged: (v) => text = v,
          ),
        ],
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(ctx),
          child: Text(cancelLabel),
        ),
        FilledButton(
          onPressed: () => Navigator.pop(ctx, text),
          child: const Text('OK'),
        ),
      ],
    ),
  );
  return value ?? '';
}

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await SystemChrome.setPreferredOrientations([
    DeviceOrientation.portraitUp,
  ]);
  SystemChrome.setSystemUIOverlayStyle(const SystemUiOverlayStyle(
    statusBarColor: Colors.transparent,
    statusBarIconBrightness: Brightness.dark,
    statusBarBrightness: Brightness.light, // iOS : fond clair, texte sombre
    systemNavigationBarColor: kPaper,
    systemNavigationBarIconBrightness: Brightness.dark,
  ));
  // Aucune permission demandee au demarrage : la position et l'appareil photo
  // le sont quand la page s'en sert (voir initState).
  runApp(const AubePilotApp());
}

/// Demande une permission Android au moment ou la page en a besoin.
Future<bool> _ask(Permission permission) async {
  try {
    return (await permission.request()).isGranted;
  } catch (_) {
    return false;
  }
}

class AubePilotApp extends StatelessWidget {
  const AubePilotApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'AubePilot',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(seedColor: kIndigo),
        scaffoldBackgroundColor: kPaper,
        useMaterial3: true,
      ),
      home: const WebHome(),
    );
  }
}

class WebHome extends StatefulWidget {
  const WebHome({super.key});

  @override
  State<WebHome> createState() => _WebHomeState();
}

class _WebHomeState extends State<WebHome> {
  late final WebViewController _controller;
  final AppLinks _appLinks = AppLinks();
  StreamSubscription<Uri>? _linkSub;
  int _progress = 0;
  bool _loading = true;
  bool _firstLoad = true; // splash plein ecran tant que rien n'est affiche
  bool _offline = false;
  int _tabIndex = 0;
  bool _dark = false; // suit le theme du site (bouton sombre/clair)
  SiteConfig? _site; // onglets et textes dans la langue de la page
  late final Future<void> _delegateReady;

  String get _cancelLabel => _site?.cancel ?? 'Annuler';

  @override
  void initState() {
    super.initState();
    final PlatformWebViewControllerCreationParams params;
    if (WebViewPlatform.instance is AndroidWebViewPlatform) {
      params = AndroidWebViewControllerCreationParams();
    } else if (WebViewPlatform.instance is WebKitWebViewPlatform) {
      params = WebKitWebViewControllerCreationParams(
        allowsInlineMediaPlayback: true,
        mediaTypesRequiringUserAction: const <PlaybackMediaTypes>{},
      );
    } else {
      params = const PlatformWebViewControllerCreationParams();
    }
    _controller = WebViewController.fromPlatformCreationParams(params)
      ..setJavaScriptMode(JavaScriptMode.unrestricted)
      ..setBackgroundColor(kPaper)
      ..addJavaScriptChannel('AubeApp',
          onMessageReceived: (m) => _onSiteReady(m.message));
    _delegateReady = _controller.setNavigationDelegate(NavigationDelegate(
        onNavigationRequest: _onNavigationRequest,
        onPageStarted: (url) {
          // Masque le chrome web le plus tot possible (evite le flash du
          // header pendant le chargement).
          unawaited(_controller.runJavaScript(kAppModeJs).catchError((_) {}));
          setState(() {
            _loading = true;
            _progress = 0;
            _offline = false;
            _syncTab(url);
          });
        },
        onProgress: (p) {
          // Seule la barre de chargement s'en sert.
          if (_loading && p != _progress) setState(() => _progress = p);
          if (_firstLoad) unawaited(_revealWhenReadable());
        },
        onPageFinished: (url) {
          unawaited(_controller.runJavaScript(kAppModeJs).catchError((_) {}));
          unawaited(_persistSession());
          if (kDebugMode) {
            final js = _captureSetup().js;
            if (js != null && js.isNotEmpty) {
              unawaited(_controller.runJavaScript(js).catchError((_) {}));
            }
          }
          setState(() {
            _loading = false;
            _firstLoad = false;
            _syncTab(url);
          });
        },
        onWebResourceError: (error) {
          // Seule une erreur de la page principale (pas une image ou un
          // script tiers) doit declencher l'ecran hors-ligne.
          if (isIgnorableLoadError(error.errorCode)) return;
          if (error.isForMainFrame ?? true) {
            setState(() {
              _offline = true;
              _loading = false;
            });
          }
        },
      ));

    final platform = _controller.platform;
    if (platform is AndroidWebViewController) {
      platform.setMediaPlaybackRequiresUserGesture(false);
      platform.setGeolocationPermissionsPromptCallbacks(
        onShowPrompt: (request) async {
          final ok = Uri.tryParse(request.origin)?.host == kSiteHost &&
              await _ask(Permission.locationWhenInUse);
          // retain seulement si accepte : un refus pourra etre change.
          return GeolocationPermissionsResponse(allow: ok, retain: ok);
        },
        onHidePrompt: () {},
      );
      platform.setOnPlatformPermissionRequest((request) {
        // Seul usage : photo de la piece d'identite chez Stripe.
        final camera = request.types
            .every((t) => t == WebViewPermissionResourceType.camera);
        unawaited(() async {
          if (camera && await _ask(Permission.camera)) {
            await request.grant();
          } else {
            await request.deny();
          }
        }());
      });
      // <input type="file"> (brevet, logo, avatar) -> selecteur natif
      platform.setOnShowFileSelector(_onShowFileSelector);
    }
    if (platform is WebKitWebViewController) {
      // Glisser depuis le bord gauche = page precedente, comme dans Safari
      // (l'iPhone n'a pas de bouton retour). <input type="file"> passe par le
      // selecteur de WKWebView (photos, appareil photo, fichiers).
      unawaited(platform.setAllowsBackForwardNavigationGestures(true));
    }

    // Sans ces gestionnaires, la WebView n'affiche pas les boites du site :
    // confirm() repond « non » tout seul et chaque bouton data-confirm
    // (valider la livraison, litige, annulation, desistement) ne fait rien.
    unawaited(_controller.setOnJavaScriptAlertDialog((request) async {
      if (mounted) {
        await showJsDialog(context, request.message, cancellable: false);
      }
    }));
    unawaited(_controller.setOnJavaScriptConfirmDialog((request) async =>
        mounted &&
        await showJsDialog(context, request.message,
            cancelLabel: _cancelLabel)));
    unawaited(_controller.setOnJavaScriptTextInputDialog((request) async =>
        mounted
            ? await showJsPrompt(context, request.message, request.defaultText,
                cancelLabel: _cancelLabel)
            : ''));

    _bootstrap();
  }

  /// Charge la page initiale : le deep link si l'app a ete ouverte via un
  /// lien pilot.aubeetoilee.com, sinon l'accueil. Puis ecoute les liens
  /// recus pendant que l'app tourne.
  Future<void> _bootstrap() async {
    // Restaure la session AVANT la premiere page : si la WebView a perdu le
    // cookie (process tue avant l'ecriture disque), le natif le reinjecte et
    // l'utilisateur arrive deja connecte.
    try {
      await kSessionChannel.invokeMethod('restoreSession');
    } catch (_) {
      // canal absent (autre plateforme / vieux binaire) : sans gravite
    }
    if (Platform.isAndroid) {
      // Fichiers du site (devis, livrables, pieces jointes) : le natif prend
      // la place de l'ecouteur du plugin, qui relancait la page sans fin.
      kSessionChannel.setMethodCallHandler((call) async {
        if (call.method == 'fileHandled') _onFileHandled();
      });
      try {
        await _delegateReady;
        await kSessionChannel.invokeMethod('attachDownloads',
            (_controller.platform as AndroidWebViewController)
                .webViewIdentifier);
      } catch (_) {}
    }
    String? webViewAgent;
    if (Platform.isIOS) {
      try {
        webViewAgent = await _controller.getUserAgent();
      } catch (_) {}
    }
    await _controller.setUserAgent(
        appUserAgent(ios: Platform.isIOS, webViewAgent: webViewAgent));
    Uri start = Uri.parse(kSiteUrl);
    if (kDebugMode) {
      final forced = _captureSetup().start;
      if (forced != null && forced.startsWith('/')) {
        start = Uri.parse('$kSiteUrl$forced');
      }
    }
    try {
      final initial = await _appLinks.getInitialLink();
      // Scheme verifie aussi : un intent forge en http:// ou autre ne doit
      // pas etre charge dans la WebView.
      if (initial != null &&
          initial.scheme == 'https' &&
          initial.host == kSiteHost) {
        start = initial;
      }
    } catch (_) {}
    _syncTab(start.toString());
    unawaited(_controller.loadRequest(start));
    // Lien recu pendant que l'app tourne (deep link a chaud) : on remet
    // l'etat a zero (sort de l'ecran hors-ligne, relance le loader, aligne
    // l'onglet) AVANT de charger, sinon l'overlay offline reste par-dessus
    // et un meme lien ne rafraichit pas l'ecran.
    _linkSub = _appLinks.uriLinkStream.listen((uri) {
      if (uri.scheme != 'https' || uri.host != kSiteHost) return;
      if (mounted) {
        setState(() {
          _offline = false;
          _loading = true;
          _syncTab(uri.toString());
        });
      }
      _controller.loadRequest(uri);
    });
  }

  FutureOr<NavigationDecision> _onNavigationRequest(
      NavigationRequest request) async {
    final uri = Uri.tryParse(request.url);
    if (uri == null) return NavigationDecision.navigate;
    // Schemes non-web, domaines tiers et telechargements -> app externe.
    // (Stripe Checkout reste DANS la WebView : il y fonctionne bien et garde
    // le parcours de paiement fluide.)
    if (shouldOpenExternally(uri, ios: Platform.isIOS)) {
      unawaited(launchUrl(uri, mode: LaunchMode.externalApplication)
          .catchError((_) => false));
      return NavigationDecision.prevent;
    }
    return NavigationDecision.navigate;
  }

  /// Debug seulement (absent du binaire publie) : mise en scene des captures
  /// de magasin depuis le simulateur. Fichier `aubepilot_capture.txt` du
  /// dossier temporaire de l'app : 1re ligne = page de depart (/pilotes/1),
  /// le reste = script joue a chaque fin de chargement (ex. AubeMap.focus(1)
  /// pour ne montrer que la fiche n° 1). Un fichier et non des variables
  /// d'environnement : sur iOS, Platform.environment est toujours vide.
  ({String? start, String? js}) _captureSetup() {
    try {
      final f = File('${Directory.systemTemp.path}/aubepilot_capture.txt');
      if (!f.existsSync()) return (start: null, js: null);
      final lines = f.readAsLinesSync();
      if (lines.isEmpty) return (start: null, js: null);
      return (start: lines.first.trim(), js: lines.skip(1).join('\n'));
    } catch (_) {
      return (start: null, js: null);
    }
  }

  /// Sauvegarde native du cookie de session apres chaque page : couvre la
  /// connexion (cookie pose) comme la deconnexion (copie effacee, pour ne
  /// pas ressusciter une session revoquee).
  Future<void> _persistSession() async {
    try {
      await kSessionChannel.invokeMethod('persistSession');
    } catch (_) {}
  }

  Future<List<String>> _onShowFileSelector(FileSelectorParams params) async {
    try {
      final result = await FilePicker.platform.pickFiles(
        allowMultiple: params.mode == FileSelectorMode.openMultiple,
        type: fileTypeFor(params.acceptTypes),
      );
      if (result == null) return <String>[];
      return result.paths
          .whereType<String>()
          .map((p) => Uri.file(p).toString())
          .toList();
    } catch (_) {
      return <String>[];
    }
  }

  /// La page est lisible : on retire le splash sans attendre la carte ni les
  /// images, et on prend ses onglets, son theme et ses messages non lus.
  void _onSiteReady(String message) {
    final site = SiteConfig.parse(message);
    if (site == null || !mounted) return;
    if (site.dark != _dark) {
      final dark = site.dark;
      SystemChrome.setSystemUIOverlayStyle(SystemUiOverlayStyle(
        statusBarColor: Colors.transparent,
        statusBarIconBrightness: dark ? Brightness.light : Brightness.dark,
        statusBarBrightness: dark ? Brightness.dark : Brightness.light,
        systemNavigationBarColor: dark ? kInk : kPaper,
        systemNavigationBarIconBrightness:
            dark ? Brightness.light : Brightness.dark,
      ));
    }
    setState(() {
      _site = site;
      _dark = site.dark;
      _firstLoad = false;
    });
  }

  /// Meme but sans le canal (page qui n'annonce rien) : le texte est la, on
  /// montre la page ; images et carte finissent de se charger sous les yeux.
  Future<void> _revealWhenReadable() async {
    try {
      final ready = await _controller.runJavaScriptReturningResult(
          "location.protocol==='https:'&&document.readyState!=='loading'");
      if (ready.toString() == 'true' && mounted && _firstLoad) {
        setState(() => _firstLoad = false);
      }
    } catch (_) {}
  }

  /// Un lien vers un fichier n'affiche pas de page : on arrete la barre de
  /// chargement ; si l'app s'est ouverte sur ce fichier, on montre l'accueil.
  void _onFileHandled() {
    if (!mounted) return;
    if (_firstLoad) {
      unawaited(_controller.loadRequest(Uri.parse(kSiteUrl)));
    } else {
      setState(() => _loading = false);
    }
  }

  /// Met en surbrillance l'onglet correspondant a la page affichee
  /// (y compris quand on y arrive par un lien interne ou un deep link).
  void _syncTab(String url) {
    final uri = Uri.tryParse(url);
    if (uri == null || uri.host != kSiteHost) return;
    _tabIndex = tabIndexForPath(uri.path) ?? _tabIndex;
  }

  Future<void> _onTabTap(int index) async {
    // Chemin donne par le site : deja dans la bonne langue, donc sans
    // redirection a chaque onglet.
    final target =
        Uri.parse('$kSiteUrl${_site?.paths[index] ?? kTabs[index].path}');
    if (index == _tabIndex && !_offline) {
      final here = Uri.tryParse(await _controller.currentUrl() ?? '');
      if (here?.path == target.path) {
        unawaited(_controller.reload()); // deja a la racine = rafraichir
        return;
      }
    }
    if (!mounted) return;
    setState(() {
      _tabIndex = index;
      _offline = false;
      _loading = true;
      _progress = 0;
    });
    unawaited(_controller.loadRequest(target));
  }

  /// Bouton retour : page precedente, sinon on quitte. (maybePop repassait
  /// par PopScope, qui le refusait : l'app ne se fermait jamais.)
  Future<void> _onBack() async {
    if (await _controller.canGoBack()) {
      await _controller.goBack();
    } else {
      await SystemNavigator.pop();
    }
  }

  void _retry() {
    setState(() {
      _offline = false;
      _loading = true;
    });
    _controller.reload();
  }

  /// Pastille des messages non lus sur l'onglet Messages.
  Widget _badge(int index, Widget icon) {
    final n = _site?.unread ?? 0;
    if (kTabs[index].path != '/messages' || n == 0) return icon;
    return Badge(label: Text(n > 99 ? '99+' : '$n'), child: icon);
  }

  @override
  void dispose() {
    _linkSub?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final topPadding = MediaQuery.of(context).padding.top;
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) unawaited(_onBack());
      },
      child: Scaffold(
        backgroundColor: _dark ? kInk : kPaper,
        body: Stack(
          children: [
            Padding(
              padding: EdgeInsets.only(top: topPadding),
              child: WebViewWidget(controller: _controller),
            ),
            if (_loading && !_firstLoad && !_offline)
              Positioned(
                top: topPadding,
                left: 0,
                right: 0,
                child: LinearProgressIndicator(
                  value: _progress > 0 ? _progress / 100 : null,
                  color: kIndigo,
                  backgroundColor: kIndigo.withValues(alpha: 0.12),
                  minHeight: 2,
                ),
              ),
            if (_firstLoad && !_offline) const SplashScreen(),
            if (_offline)
              OfflineScreen(
                onRetry: _retry,
                dark: _dark,
                title: _site?.offlineTitle,
                text: _site?.offlineText,
                retry: _site?.retry,
              ),
          ],
        ),
        bottomNavigationBar: _firstLoad
            ? null // pas de barre pendant le splash
            : Theme(
                // suit le theme du site (bouton sombre/clair du header)
                data: ThemeData(
                  colorScheme: ColorScheme.fromSeed(
                    seedColor: kIndigo,
                    brightness: _dark ? Brightness.dark : Brightness.light,
                  ),
                  useMaterial3: true,
                ),
                child: NavigationBar(
                  selectedIndex: _tabIndex,
                  onDestinationSelected: _onTabTap,
                  backgroundColor: _dark ? kInk : kPaper,
                  indicatorColor: kIndigo.withValues(alpha: 0.18),
                  height: 64,
                  labelBehavior:
                      NavigationDestinationLabelBehavior.alwaysShow,
                  destinations: [
                    for (final (i, tab) in kTabs.indexed)
                      NavigationDestination(
                        icon: _badge(i, Icon(tab.icon)),
                        selectedIcon: _badge(
                            i,
                            Icon(tab.activeIcon,
                                color: _dark ? kPaper : kIndigo)),
                        label: _site?.labels[i] ?? tab.label,
                      ),
                  ],
                ),
              ),
      ),
    );
  }
}

/// Splash plein ecran affiche pendant le tout premier chargement.
class SplashScreen extends StatelessWidget {
  const SplashScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Container(
      color: kBrandNavy,
      alignment: Alignment.center,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Image.asset('assets/logo-mark-white.png', width: 84, height: 84),
          const SizedBox(height: 18),
          const Text.rich(
            TextSpan(
              children: [
                TextSpan(
                  text: 'Aube',
                  style: TextStyle(fontWeight: FontWeight.w800),
                ),
                TextSpan(
                  text: 'Pilot',
                  style: TextStyle(fontWeight: FontWeight.w400),
                ),
              ],
            ),
            style: TextStyle(color: kPaper, fontSize: 28, letterSpacing: 0.2),
          ),
          const SizedBox(height: 6),
          Text(
            "L'AUBE ÉTOILÉE",
            style: TextStyle(
              color: kPaper.withValues(alpha: 0.55),
              fontSize: 11,
              letterSpacing: 3,
            ),
          ),
          const SizedBox(height: 28),
          const SizedBox(
            width: 22,
            height: 22,
            child: CircularProgressIndicator(
              color: kBrandSky,
              strokeWidth: 2.5,
            ),
          ),
        ],
      ),
    );
  }
}

/// Ecran natif affiche quand le site est injoignable (avion, zone blanche…).
class OfflineScreen extends StatelessWidget {
  const OfflineScreen({
    super.key,
    required this.onRetry,
    this.dark = false,
    String? title,
    String? text,
    String? retry,
  })  : title = title ?? 'Connexion impossible',
        text = text ??
            'Vérifiez votre connexion internet,\npuis réessayez.',
        retry = retry ?? 'Réessayer';

  final VoidCallback onRetry;
  final bool dark;
  final String title;
  final String text;
  final String retry;

  @override
  Widget build(BuildContext context) {
    final paper = dark ? kInk : kPaper;
    final ink = dark ? kPaper : kInk;
    return Container(
      color: paper,
      alignment: Alignment.center,
      padding: const EdgeInsets.all(32),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(Icons.cloud_off_rounded,
              size: 56, color: ink.withValues(alpha: 0.35)),
          const SizedBox(height: 20),
          Text(
            title,
            textAlign: TextAlign.center,
            style: TextStyle(
              color: ink,
              fontSize: 20,
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: 8),
          Text(
            text,
            textAlign: TextAlign.center,
            style: TextStyle(color: ink.withValues(alpha: 0.6), height: 1.4),
          ),
          const SizedBox(height: 24),
          FilledButton(
            onPressed: onRetry,
            style: FilledButton.styleFrom(
              backgroundColor: ink,
              foregroundColor: paper,
              padding:
                  const EdgeInsets.symmetric(horizontal: 28, vertical: 14),
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(999),
              ),
            ),
            child: Text(retry),
          ),
        ],
      ),
    );
  }
}
