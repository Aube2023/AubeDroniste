// Tests unitaires des fonctions PURES de routage (sans WebView ni device) :
//  - tabIndexForPath : quel onglet natif surligner pour un chemin donne
//  - shouldOpenExternally : quelle URL sort de la WebView (app/navigateur)
import 'dart:convert';

import 'package:file_picker/file_picker.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:aubepilot/main.dart';

void main() {
  group('tabIndexForPath', () {
    test('accueil', () => expect(tabIndexForPath('/'), 0));
    test('missions', () => expect(tabIndexForPath('/missions'), 1));
    test('detail mission -> onglet missions',
        () => expect(tabIndexForPath('/missions/12'), 1));
    test('pilotes', () => expect(tabIndexForPath('/pilotes'), 2));
    test('detail pilote -> onglet pilotes',
        () => expect(tabIndexForPath('/pilotes/7'), 2));
    test('espace', () => expect(tabIndexForPath('/espace'), 4));
    test('espace pilote -> espace',
        () => expect(tabIndexForPath('/espace/pilote'), 4));
    test('reservations -> espace',
        () => expect(tabIndexForPath('/reservations/5'), 4));
    test('connexion -> espace', () => expect(tabIndexForPath('/connexion'), 4));
    test('inscription -> espace',
        () => expect(tabIndexForPath('/inscription'), 4));
    test('messages', () => expect(tabIndexForPath('/messages/3/9'), 3));
    test('pages en anglais, chinois traditionnel', () {
      expect(tabIndexForPath('/en'), 0);
      expect(tabIndexForPath('/en/missions/12'), 1);
      expect(tabIndexForPath('/zh-hant/pilotes'), 2);
      expect(tabIndexForPath('/ar/connexion'), 4);
    });
    test('page transverse -> null (garde l onglet courant)',
        () => expect(tabIndexForPath('/cgu'), isNull));
  });

  group('shouldOpenExternally', () {
    Uri u(String s) => Uri.parse(s);
    const site = 'https://pilot.aubeetoilee.com';

    test('mailto -> externe',
        () => expect(shouldOpenExternally(u('mailto:a@b.com')), isTrue));
    test('tel -> externe',
        () => expect(shouldOpenExternally(u('tel:+33600000000')), isTrue));
    test('fichiers du site -> INTERNE (le natif a la session)', () {
      for (final p in [
        '/reservations/1/devis.pdf',
        '/media/x.jpg',
        '/pilotes/1/brevets/2/document',
        '/reservations/1/livrables/2/download',
      ]) {
        expect(shouldOpenExternally(u('$site$p')), isFalse, reason: p);
      }
    });
    test('Stripe checkout -> INTERNE (reste dans la WebView)',
        () => expect(
            shouldOpenExternally(u('https://checkout.stripe.com/pay/x')),
            isFalse));
    test('page du site -> INTERNE',
        () => expect(shouldOpenExternally(u('$site/missions')), isFalse));
    test('domaine tiers -> externe',
        () => expect(
            shouldOpenExternally(u('https://www.facebook.com/x')), isTrue));
    test('domaine usurpateur evilstripe.com -> externe (anti-phishing)',
        () => expect(
            shouldOpenExternally(u('https://evilstripe.com/pay/x')), isTrue));
    test('domaine usurpateur evilstripe.network -> externe',
        () => expect(shouldOpenExternally(u('https://evilstripe.network/x')),
            isTrue));
    test('vrai sous-domaine Stripe (js.stripe.com) -> INTERNE',
        () => expect(
            shouldOpenExternally(u('https://js.stripe.com/v3/')), isFalse));
    test('hote usurpateur du site (....evil.com) -> externe',
        () => expect(
            shouldOpenExternally(
                u('https://pilot.aubeetoilee.com.evil.com/connexion')),
            isTrue));
  });

  group('shouldOpenExternally sur iOS (documents dans la WebView)', () {
    Uri u(String s) => Uri.parse(s);
    const site = 'https://pilot.aubeetoilee.com';
    bool ios(String s) => shouldOpenExternally(u(s), ios: true);

    test('pdf (devis) -> INTERNE, garde la session',
        () => expect(ios('$site/reservations/1/devis.pdf'), isFalse));
    test('document (brevet) -> INTERNE',
        () => expect(ios('$site/pilotes/1/brevets/2/document'), isFalse));
    test('download (livrable) -> toujours externe',
        () => expect(ios('$site/reservations/1/livrables/2/download'), isTrue));
    test('mailto -> toujours externe',
        () => expect(ios('mailto:a@b.com'), isTrue));
    test('domaine tiers -> toujours externe',
        () => expect(ios('https://www.facebook.com/x'), isTrue));
  });

  group('isIgnorableLoadError', () {
    test('annulation WKWebView (-999) ignoree',
        () => expect(isIgnorableLoadError(-999), isTrue));
    test('chargement interrompu WKWebView (102) ignore',
        () => expect(isIgnorableLoadError(102), isTrue));
    test('hote introuvable iOS (-1003) -> hors-ligne',
        () => expect(isIgnorableLoadError(-1003), isFalse));
    test('pas de reseau iOS (-1009) -> hors-ligne',
        () => expect(isIgnorableLoadError(-1009), isFalse));
    test('Android ERROR_HOST_LOOKUP (-2) -> hors-ligne',
        () => expect(isIgnorableLoadError(-2), isFalse));
  });

  group('appUserAgent', () {
    const safari = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) '
        'AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148';
    test('Android : agent court inchange',
        () => expect(appUserAgent(ios: false),
            'AubePilotMobile/$kAppVersion (Android)'));
    test('iOS : marque ajoutee a l agent de la WebView',
        () => expect(appUserAgent(ios: true, webViewAgent: safari),
            '$safari AubePilotMobile/$kAppVersion (iOS)'));
    test('iOS sans agent de la WebView : marque seule',
        () => expect(appUserAgent(ios: true),
            'AubePilotMobile/$kAppVersion (iOS)'));
    test('le serveur reconnait l app (app.APP_UA_MARK)',
        () => expect(
            appUserAgent(ios: true, webViewAgent: safari)
                .toLowerCase()
                .contains('aubepilotmobile'),
            isTrue));
  });

  group('SiteConfig.parse', () {
    Map<String, dynamic> cfg() => {
          'tabs': [
            for (final t in kTabs) {'path': '/en${t.path}', 'label': t.label}
          ],
          'unread': 4,
          'theme': 'dark',
          'cancel': 'Cancel',
        };
    test('message du site', () {
      final s = SiteConfig.parse(jsonEncode(cfg()))!;
      expect(s.paths[1], '/en/missions');
      expect(s.unread, 4);
      expect(s.dark, isTrue);
      expect(s.cancel, 'Cancel');
    });
    test('chemin vers un autre site refuse', () {
      for (final p in ['//evil.com', 'https://evil.com', '@evil.com']) {
        final c = cfg();
        (c['tabs'] as List)[0]['path'] = p;
        expect(SiteConfig.parse(jsonEncode(c)), isNull, reason: p);
      }
    });
    test('message illisible ou incomplet refuse', () {
      expect(SiteConfig.parse('pas du json'), isNull);
      expect(SiteConfig.parse('{"tabs":[]}'), isNull);
      expect(SiteConfig.parse('[]'), isNull);
    });
  });

  group('fileTypeFor', () {
    test('photo seule -> galerie', () {
      expect(fileTypeFor(['image/png', 'image/jpeg']), FileType.image);
      expect(fileTypeFor(['.png,.jpg', '.webp']), FileType.image);
    });
    test('photo ou video -> galerie complete',
        () => expect(fileTypeFor(['image/*', '.heic', 'video/mp4']),
            FileType.media));
    test('messages (image/*,.pdf) -> tous les fichiers',
        () => expect(fileTypeFor(['image/*', '.pdf', '.kml']), FileType.any));
    test('rien de precise -> tous les fichiers',
        () => expect(fileTypeFor(['']), FileType.any));
  });
}
