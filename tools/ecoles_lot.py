#!/usr/bin/env python3
"""ecoles_lot.py : fabrique un lot d'invitations aux ecoles de drone, dans la langue de chaque pays.

python3 tools/ecoles_lot.py candidats.json prospection/envoi_gmail_AAAA-MM-JJ_ecoles.json [liste.txt]
liste.txt : lignes « site|nom|pays ISO|langue » ; sans elle, le premier lot (CHOIX, deja envoye le 2026-12-16).
candidats.json : [{site, courriel, page, ...}] (adresse LUE sur le site officiel, page notee). N'envoie rien :
l'envoi se fait ensuite par tools/envoi_gmail.py, un courriel a la fois."""
import json, sys, datetime
# site | nom | pays ISO | langue
CHOIX = """
gdronesolutions.com|Global Drone Solutions|AU|en
idronetrain.com|iDrone Train|AU|en
aaa.edu.au|ACE Aviation|AU|en
interspacialaviation.com.au|Interspacial Aviation|AU|en
droneit.com.au|Droneit|AU|en
uavair.com.au|UAVAIR|AU|en
uncrewedaviation.com.au|Uncrewed Aviation|AU|en
aviassist.com.au|Aviassist|AU|en
wickedcopters.edu.au|Wicked Copters|AU|en
fullhorizondrones.net.au|Full Horizon Drones|AU|en
totalrpa.com.au|Total RPA|AU|en
fpvaustralia.com.au|FPV Australia|AU|en
nzdronesacademy.co.nz|NZ Drones Academy|NZ|en
dronetrust.co.nz|DroneTrust|NZ|en
fenixuas.nz|FenixUAS|NZ|en
flyuav.co.nz|FlyUAV|NZ|en
dronepilotacademy.co.uk|Drone Pilot Academy|GB|en
iprosurv.com|Iprosurv|GB|en
uavacademy.co.uk|The UAV Academy|GB|en
blueskiesdronetraining.com|Blue Skies Drone Training|GB|en
ruas.co.uk|RUAS|GB|en
commercialdronetraining.co.uk|Commercial Drone Training|GB|en
heliguy.com|heliguy|GB|en
uavhub.com|UAVHUB|GB|en
uav8.co|UAV8|GB|en
avtrain.aero|Avtrain|IE|en
flyryte.com|FlyRyte|IE|en
safedrone.ie|SafeDrone|IE|en
droneuniversities.com|Drone Universities|US|en
dartdrones.com|DARTdrones|US|en
pilotinstitute.com|Pilot Institute|US|en
crossflightskysolutions.com|CrossFlight Sky Solutions|US|en
thertc.org|The RTC|US|en
dronepathshala.in|Drone Pathshala|IN|en
rptoindia.com|RPTO India|IN|en
marutdroneacademy.com|Marut Drone Academy|IN|en
thedronedestination.com|Drone Destination|IN|en
neosky.co.in|NeoSky|IN|en
flywithgati.com|Gati|IN|en
casrrpto.com|CASR RPTO|IN|en
yalirpto.com|Yali RPTO|IN|en
dronector.com|Dronector|KE|en
stablegen.co.ke|Stablegen Drones East|KE|en
africanairgroup.com|Africanair Group|KE|en
eagledrone.africa|Eagle Drone Services|KE|en
flyuavi.co|UAV Industries|ZA|en
ntsuaviation.com|Ntsu Drone Academy|ZA|en
drone-x.co.za|Drone-X|ZA|en
droneitsa.co.za|Drone iT|ZA|en
focusair.co.za|Focus Air|ZA|en
arcoaviationacademy.com|ARCO Aviation Academy|NG|en
tedpta.ac.tz|TEDPTA|TZ|en
flyquestdronecentre.com|FlyQuest Drone Centre|UG|en
prowingszambia.co.zm|ProWings Zambia|ZM|en
droneuniversity.co.zw|Drone University|ZW|en
dfa.sg|Drone Flying Academy|SG|en
drone.edu.my|Asia Drone Technical Academy|MY|en
droneacademy-asia.com|Drone Academy Asia|MY|en
melaaha.ae|Melaaha Drones|AE|en
rcgacademy.com|RCG Academy|AE|en
flighthubacademy.ae|Flight Hub Academy|AE|en
dronejordan.com|Drone Jordan|JO|ar
ifdc.om|Ibn Firnas Drone Center|OM|ar
drone-up-academy.com|Drone Up Academy|FR|fr
telepilote.org|TELEPILOTE|FR|fr
frenchidrone.com|Frenchi Drone|FR|fr
format-drone.com|FORMAT-DRONE|FR|fr
institutdudrone.fr|L'institut du drone|FR|fr
cfad.fr|CFAD|FR|fr
droneprecisionsuisse.ch|Drone Précision Suisse|CH|fr
fly-and-film.com|Fly and Film|CH|fr
ecole-suisse-drone.ch|École suisse du drone|CH|fr
ci-droneacademy.com|Côte d'Ivoire Drone Academy|CI|fr
droneacademie.ci|Drone Académie|CI|fr
minutedrone.com|Minute Drone|SN|fr
aerocursos.bo|Aerocursos CG Bolivia|BO|es
academiadronchile.cl|Academia de Drones Chile|CL|es
dronemedia.cl|DroneMedia|CL|es
aerocursoscg.cl|Aerocursos CG|CL|es
altitudsur.cl|Altitud Sur|CL|es
iaerocol.co|IAEROCOL|CO|es
go-drone.co|Go-Drone|CO|es
colombiadron.club|Colombia Dron Club|CO|es
escuelaaeronautica.edu.co|Escuela Aeronáutica de Colombia|CO|es
leaacr.com|LEAA|CR|es
aeronautsystems.com|Aeronaut Systems|EC|es
drone.academy|Drone Academy|MX|es
dronesmexico.mx|Drones México|MX|es
aerohimalaya.edu.pe|Escuela Aeronáutica Himalaya|PE|es
dronesvip.com.py|Drones VIP Paraguay|PY|es
incasrl.com.ar|Instituto de Capacitación Aeronáutica|AR|es
ilac.com.ar|ILAC|AR|es
planoramica.com|Planorámica|ES|es
eagledron.es|EagleDron|ES|es
grupobluedrone.com|Grupo BlueDrone|ES|es
drovinci.com|Drovinci|ES|es
aerotablada.com|Aerotablada|ES|es
futuriste.com.br|Futuriste|BR|pt
itarc.org|ITARC|BR|pt
dronevisual.com|Drone Visual|BR|pt
t4drones.com|T4 Drones|BR|pt
agroacademy.agr.br|AgroAcademy|BR|pt
rgdrones.pt|RG Drones|PT|pt
squadronefly.it|Squadrone|IT|it
academy.immodrone.it|Immodrone Academy|IT|it
fly-academy.it|Fly Academy|IT|it
flyscabris.it|Flyscabris|IT|it
omnidrones.eu|OmniDrones|NL|nl
droneclass.nl|Drone Class|NL|nl
droneflightacademy.eu|Drone Flight Academy|NL|nl
adstokyo.com|airWorkドローンアカデミー|JP|ja
sky-friends.academy|SKY FRIENDS ACADEMY|JP|ja
napa-drone-academy.com|NAPAドローンアカデミー|JP|ja
k-da.co.kr|한국드론교육원|KR|ko
ggdrone.co.kr|경기드론아카데미|KR|ko
dronexr.org|DroneXR|TH|th
droneentry.com|Drone Entry|TH|th
dronethaitraining.com|Drone Thai Training Center|TH|th
dronedutech.com|Drone Edutech|ID|id
dronepilotacademy.id|Drone Pilot Academy|ID|id
droneakademiet.no|Droneakademiet|NO|nb
uas-i.se|UAS Intelligence|SE|sv
arklab.tw|ARKLAB 飛行學院|TW|zh-hant
"""
PIED = "Nicolas Breidi\n{f}, L'Aube Étoilée\n8877 rue Lajeunesse, Montréal (Québec) H2M 1R8, Canada\n\n"
T = {
"en": ("{n}: list your drone school for free on AubePilot", """Hello,

I came across {n} on your website. I run AubePilot (https://pilot.aubeetoilee.com), a worldwide platform for drone pilots, and we are opening it to drone schools.

The idea is simple: list drone schools from every country in one place, so that people who want to learn to fly can find you, wherever they are searching from.

- your school gets its own public page: courses, city, languages, photos and website;
- it appears on our world map, with a "School" badge;
- future pilots write to you directly from your page;
- listing is free, with no subscription.

The platform is young and the first schools have just signed up: you would be among the first.

Register your school: {l}

Any question or suggestion? Just reply to this email.
""", "Founder", "To stop receiving our messages, a simple reply is enough."),
"fr": ("{n} : votre école de drone référencée gratuitement sur AubePilot", """Bonjour,

J'ai découvert {n} sur votre site. Je dirige AubePilot (https://pilot.aubeetoilee.com), une plateforme mondiale de pilotes de drone, et nous l'ouvrons aux écoles.

L'idée est simple : réunir au même endroit les écoles de drone de tous les pays, pour que les gens qui veulent apprendre à voler vous trouvent, d'où qu'ils cherchent.

- votre école a sa page publique : formations, ville, langues, photos et site web ;
- elle apparaît sur notre carte du monde, avec un badge « École » ;
- les futurs pilotes vous écrivent directement depuis votre page ;
- le référencement est gratuit, sans abonnement.

La plateforme est jeune et les premières écoles viennent de s'inscrire : vous seriez parmi les premières.

Inscrire votre école : {l}

Une question ou une suggestion ? Répondez simplement à ce courriel.
""", "Fondateur", "Pour ne plus recevoir nos messages, une simple réponse suffit."),
"es": ("{n}: su escuela de drones, gratis en AubePilot", """Hola:

He conocido {n} a través de su sitio web. Dirijo AubePilot (https://pilot.aubeetoilee.com), una plataforma mundial de pilotos de drones, y la estamos abriendo a las escuelas.

La idea es sencilla: reunir en un solo lugar las escuelas de drones de todos los países, para que quienes quieren aprender a volar les encuentren, busquen desde donde busquen.

- su escuela tiene su propia página pública: cursos, ciudad, idiomas, fotos y sitio web;
- aparece en nuestro mapa mundial, con la insignia «Escuela»;
- los futuros pilotos les escriben directamente desde su página;
- aparecer es gratis, sin suscripción.

La plataforma es joven y las primeras escuelas acaban de inscribirse: ustedes estarían entre las primeras.

Inscribir su escuela: {l}

¿Alguna pregunta o sugerencia? Basta con responder a este correo.
""", "Fundador", "Para no recibir más mensajes nuestros, basta con responder a este correo."),
"pt": ("{n}: a sua escola de drones, grátis no AubePilot", """Olá,

Conheci {n} pelo seu site. Dirijo o AubePilot (https://pilot.aubeetoilee.com), uma plataforma mundial de pilotos de drone, e estamos a abri-la às escolas.

A ideia é simples: reunir num só lugar as escolas de drones de todos os países, para que quem quer aprender a voar encontre a sua escola, de onde quer que pesquise.

- a sua escola tem a sua própria página pública: cursos, cidade, idiomas, fotos e site;
- aparece no nosso mapa mundial, com o selo «Escola»;
- os futuros pilotos escrevem diretamente a partir da sua página;
- a inscrição é gratuita, sem assinatura.

A plataforma é jovem e as primeiras escolas acabam de se inscrever: a sua estaria entre as primeiras.

Inscrever a sua escola: {l}

Alguma pergunta ou sugestão? Basta responder a este e-mail.
""", "Fundador", "Para não receber mais mensagens nossas, basta responder a este e-mail."),
"it": ("{n}: la vostra scuola di droni gratis su AubePilot", """Buongiorno,

ho conosciuto {n} dal vostro sito. Dirigo AubePilot (https://pilot.aubeetoilee.com), una piattaforma mondiale di piloti di droni, e la stiamo aprendo alle scuole.

L'idea è semplice: riunire in un unico posto le scuole di droni di tutti i Paesi, così chi vuole imparare a volare può trovarvi, da qualunque luogo cerchi.

- la vostra scuola ha una propria pagina pubblica: corsi, città, lingue, foto e sito web;
- compare sulla nostra mappa del mondo, con il badge «Scuola»;
- i futuri piloti vi scrivono direttamente dalla vostra pagina;
- l'iscrizione è gratuita, senza abbonamento.

La piattaforma è giovane e le prime scuole si sono appena iscritte: sareste tra le prime.

Iscrivere la vostra scuola: {l}

Domande o suggerimenti? Basta rispondere a questa e-mail.
""", "Fondatore", "Per non ricevere più i nostri messaggi, basta rispondere a questa e-mail."),
"nl": ("{n}: uw droneschool gratis op AubePilot", """Hallo,

Ik vond {n} via uw website. Ik leid AubePilot (https://pilot.aubeetoilee.com), een wereldwijd platform voor dronepiloten, en we stellen het nu open voor scholen.

Het idee is eenvoudig: dronescholen uit alle landen op één plek samenbrengen, zodat mensen die willen leren vliegen u kunnen vinden, waar ze ook zoeken.

- uw school krijgt een eigen openbare pagina: opleidingen, stad, talen, foto's en website;
- ze verschijnt op onze wereldkaart, met het label "School";
- toekomstige piloten schrijven u rechtstreeks vanaf uw pagina;
- de vermelding is gratis, zonder abonnement.

Het platform is jong en de eerste scholen hebben zich net ingeschreven: u zou bij de eersten zijn.

Uw school inschrijven: {l}

Vragen of suggesties? Antwoord gewoon op deze e-mail.
""", "Oprichter", "Wilt u geen berichten meer ontvangen? Een kort antwoord volstaat."),
"ja": ("{n}様：ドローンスクールをAubePilotに無料で掲載しませんか", """ご担当者様

突然のご連絡失礼いたします。貴校のウェブサイトで{n}を拝見しました。私は、世界中のドローンパイロットのためのプラットフォーム「AubePilot」（https://pilot.aubeetoilee.com）を運営しており、このたびドローンスクールの掲載を始めます。

目的はシンプルです。世界各国のドローンスクールを一か所に集め、操縦を学びたい人がどこからでも貴校を見つけられるようにすることです。

・貴校専用の公開ページ（講習内容、所在地、対応言語、写真、ウェブサイト）
・世界地図に「スクール」のバッジ付きで表示
・受講希望者がページから直接お問い合わせ可能
・掲載は無料、月額料金なし

まだ新しいプラットフォームで、最初のスクールが登録を始めたところです。今ご登録いただければ、最初期の掲載校となります。

スクールの登録はこちら：{l}

ご質問やご意見は、このメールへの返信でお知らせください。
""", "代表", "今後のご連絡が不要な場合は、このメールにご返信ください。"),
"ko": ("{n}: AubePilot에 드론 교육원을 무료로 등록하세요", """안녕하세요,

웹사이트를 통해 {n}을(를) 알게 되었습니다. 저는 전 세계 드론 조종사를 위한 플랫폼 AubePilot(https://pilot.aubeetoilee.com)을 운영하고 있으며, 이제 드론 교육 기관에도 문을 열고 있습니다.

취지는 간단합니다. 세계 각국의 드론 교육원을 한곳에 모아, 비행을 배우고 싶은 사람들이 어디에서든 교육원을 찾을 수 있게 하는 것입니다.

- 교육원 전용 공개 페이지: 교육 과정, 도시, 언어, 사진, 웹사이트
- 세계 지도에 '교육기관' 배지와 함께 표시
- 예비 조종사가 페이지에서 직접 문의
- 등록 무료, 구독료 없음

아직 초기 단계의 플랫폼으로, 첫 교육 기관들이 막 등록을 시작했습니다. 지금 등록하시면 첫 번째 교육원 중 하나가 됩니다.

교육원 등록: {l}

질문이나 의견이 있으시면 이 메일에 회신해 주세요.
""", "대표", "더 이상 메일을 원하지 않으시면 이 메일에 회신해 주시면 됩니다."),
"th": ("{n}: ลงรายชื่อโรงเรียนโดรนของคุณบน AubePilot ฟรี", """สวัสดีครับ

ผมรู้จัก {n} จากเว็บไซต์ของคุณ ผมดูแล AubePilot (https://pilot.aubeetoilee.com) แพลตฟอร์มระดับโลกสำหรับนักบินโดรน และตอนนี้เรากำลังเปิดรับโรงเรียนสอนบินโดรน

แนวคิดนั้นเรียบง่าย คือรวบรวมโรงเรียนสอนบินโดรนจากทุกประเทศไว้ในที่เดียว เพื่อให้คนที่อยากเรียนบินค้นพบคุณได้ ไม่ว่าจะค้นหาจากที่ใด

- โรงเรียนของคุณมีหน้าสาธารณะของตัวเอง: หลักสูตร เมือง ภาษา รูปภาพ และเว็บไซต์
- ปรากฏบนแผนที่โลกของเราพร้อมป้าย "โรงเรียน"
- ผู้ที่สนใจเรียนส่งข้อความถึงคุณได้โดยตรงจากหน้านั้น
- ลงรายชื่อฟรี ไม่มีค่าสมาชิก

แพลตฟอร์มของเรายังใหม่และโรงเรียนแรก ๆ เพิ่งลงทะเบียน คุณจะเป็นหนึ่งในโรงเรียนกลุ่มแรก

ลงทะเบียนโรงเรียน: {l}

หากมีคำถามหรือข้อเสนอแนะ ตอบกลับอีเมลนี้ได้เลยครับ
""", "ผู้ก่อตั้ง", "หากไม่ต้องการรับข้อความจากเราอีก เพียงตอบกลับอีเมลนี้"),
"id": ("{n}: daftarkan sekolah drone Anda gratis di AubePilot", """Halo,

Saya menemukan {n} melalui situs web Anda. Saya mengelola AubePilot (https://pilot.aubeetoilee.com), platform dunia untuk pilot drone, dan kini kami membukanya untuk sekolah drone.

Idenya sederhana: mengumpulkan sekolah drone dari semua negara di satu tempat, agar orang yang ingin belajar terbang dapat menemukan Anda dari mana pun mereka mencari.

- sekolah Anda memiliki halaman publik sendiri: kursus, kota, bahasa, foto, dan situs web;
- tampil di peta dunia kami dengan lencana "Sekolah";
- calon pilot menulis langsung kepada Anda dari halaman itu;
- pendaftaran gratis, tanpa biaya langganan.

Platform ini masih muda dan sekolah-sekolah pertama baru saja mendaftar: Anda akan menjadi salah satu yang pertama.

Daftarkan sekolah Anda: {l}

Ada pertanyaan atau saran? Cukup balas email ini.
""", "Pendiri", "Jika tidak ingin menerima pesan kami lagi, cukup balas email ini."),
"ar": ("{n}: أدرجوا مدرستكم لتعليم الدرون مجانًا على AubePilot", """مرحبًا،

تعرّفت على {n} من خلال موقعكم الإلكتروني. أدير AubePilot (https://pilot.aubeetoilee.com)، وهي منصة عالمية لطياري الدرون، ونحن نفتحها الآن لمدارس التدريب.

الفكرة بسيطة: جمع مدارس الدرون من جميع البلدان في مكان واحد، ليجدكم كل من يرغب في تعلّم الطيران، أينما كان يبحث.

- صفحة عامة خاصة بمدرستكم: الدورات والمدينة واللغات والصور والموقع الإلكتروني؛
- تظهر على خريطتنا العالمية مع شارة «مدرسة»؛
- يراسلكم الطيارون المستقبليون مباشرة من صفحتكم؛
- الإدراج مجاني، دون أي اشتراك.

المنصة حديثة وقد سجّلت أولى المدارس للتو: ستكونون من بين الأوائل.

تسجيل مدرستكم: {l}

لأي سؤال أو اقتراح، يكفي الرد على هذه الرسالة.
""", "المؤسس", "لعدم تلقي رسائلنا مجددًا، يكفي الرد على هذه الرسالة."),
"nb": ("{n}: få droneskolen deres gratis på AubePilot", """Hei,

Jeg fant {n} via nettsiden deres. Jeg driver AubePilot (https://pilot.aubeetoilee.com), en verdensomspennende plattform for dronepiloter, og nå åpner vi den for droneskoler.

Ideen er enkel: å samle droneskoler fra alle land på ett sted, slik at folk som vil lære å fly, finner dere uansett hvor de søker fra.

- skolen får sin egen offentlige side: kurs, by, språk, bilder og nettsted;
- den vises på verdenskartet vårt med et «Skole»-merke;
- fremtidige piloter skriver direkte til dere fra siden;
- oppføringen er gratis, uten abonnement.

Plattformen er ung, og de første skolene har nettopp registrert seg: dere ville være blant de første.

Registrer skolen: {l}

Spørsmål eller forslag? Bare svar på denne e-posten.
""", "Grunnlegger", "Ønsker dere ikke flere meldinger fra oss, holder det å svare på denne e-posten."),
"sv": ("{n}: er drönarskola gratis på AubePilot", """Hej,

Jag hittade {n} via er webbplats. Jag driver AubePilot (https://pilot.aubeetoilee.com), en världsomspännande plattform för drönarpiloter, och nu öppnar vi den för drönarskolor.

Idén är enkel: att samla drönarskolor från alla länder på ett ställe, så att de som vill lära sig flyga hittar er var de än söker ifrån.

- skolan får en egen offentlig sida: kurser, ort, språk, bilder och webbplats;
- den syns på vår världskarta med märket "Skola";
- blivande piloter skriver direkt till er från sidan;
- det är gratis att synas, utan abonnemang.

Plattformen är ung och de första skolorna har precis registrerat sig: ni skulle vara bland de första.

Registrera skolan: {l}

Frågor eller förslag? Svara bara på det här mejlet.
""", "Grundare", "Vill ni inte få fler meddelanden räcker det med ett kort svar."),
"zh-hant": ("{n}：免費將您的無人機學校刊登於 AubePilot", """您好：

我從貴校網站認識了 {n}。我經營 AubePilot（https://pilot.aubeetoilee.com），這是一個面向全球無人機飛手的平台，現在也開放給無人機培訓學校。

想法很簡單：把各國的無人機學校集中在同一個地方，讓想學飛行的人無論從哪裡搜尋，都能找到您。

- 貴校擁有專屬公開頁面：課程、城市、語言、照片與網站；
- 顯示在我們的世界地圖上，並附有「學校」標章；
- 未來的飛手可直接從頁面與您聯絡；
- 免費刊登，無需訂閱。

平台剛起步，首批學校才剛剛登記，您將是最早加入的學校之一。

登記您的學校：{l}

如有任何問題或建議，直接回覆此郵件即可。
""", "創辦人", "若不想再收到我們的訊息，回覆此郵件即可。"),
"el": ("{n}: η σχολή drone σας δωρεάν στο AubePilot", """Καλησπέρα σας,

Βρήκα τη σχολή {n} από την ιστοσελίδα σας. Διευθύνω το AubePilot (https://pilot.aubeetoilee.com), μια παγκόσμια πλατφόρμα για χειριστές drone, και την ανοίγουμε τώρα στις σχολές.

Η ιδέα είναι απλή: να συγκεντρώσουμε σε ένα μέρος τις σχολές drone από όλες τις χώρες, ώστε όσοι θέλουν να μάθουν να πετούν να σας βρίσκουν, από όπου κι αν ψάχνουν.

- η σχολή σας έχει τη δική της δημόσια σελίδα: μαθήματα, πόλη, γλώσσες, φωτογραφίες και ιστοσελίδα·
- εμφανίζεται στον παγκόσμιο χάρτη μας, με την ένδειξη «Σχολή»·
- οι μελλοντικοί χειριστές σας γράφουν απευθείας από τη σελίδα σας·
- η καταχώριση είναι δωρεάν, χωρίς συνδρομή.

Η πλατφόρμα είναι νέα και οι πρώτες σχολές μόλις εγγράφηκαν: θα είστε από τις πρώτες.

Εγγραφή της σχολής σας: {l}

Για ερωτήσεις ή προτάσεις, απαντήστε απλώς σε αυτό το μήνυμα.
""", "Ιδρυτής", "Αν δεν θέλετε να λαμβάνετε άλλα μηνύματά μας, αρκεί μια απάντηση."),
"tr": ("{n}: drone okulunuz AubePilot'ta ücretsiz yer alsın", """Merhaba,

{n} ile web siteniz üzerinden tanıştım. Drone pilotları için dünya çapında bir platform olan AubePilot'u (https://pilot.aubeetoilee.com) yönetiyorum ve platformu şimdi drone okullarına açıyoruz.

Fikir basit: tüm ülkelerin drone okullarını tek bir yerde toplamak; böylece uçmayı öğrenmek isteyenler nereden ararlarsa arasınlar sizi bulabilsin.

- okulunuzun kendi herkese açık sayfası olur: eğitimler, şehir, diller, fotoğraflar ve web sitesi;
- dünya haritamızda "Okul" rozetiyle görünür;
- pilot adayları size doğrudan sayfanızdan yazar;
- kayıt ücretsizdir, abonelik yoktur.

Platform henüz yeni ve ilk okullar daha yeni kaydoldu: siz de ilkler arasında olursunuz.

Okulunuzu kaydedin: {l}

Soru veya önerileriniz için bu e-postayı yanıtlamanız yeterli.
""", "Kurucu", "Bizden başka mesaj almak istemiyorsanız bu e-postayı yanıtlamanız yeterli."),
"ro": ("{n}: școala dvs. de drone, gratuit pe AubePilot", """Bună ziua,

Am descoperit {n} pe site-ul dvs. Conduc AubePilot (https://pilot.aubeetoilee.com), o platformă mondială pentru piloți de drone, pe care o deschidem acum și școlilor.

Ideea este simplă: să adunăm într-un singur loc școlile de drone din toate țările, pentru ca oamenii care vor să învețe să zboare să vă găsească, de oriunde ar căuta.

- școala dvs. are propria pagină publică: cursuri, oraș, limbi, fotografii și site web;
- apare pe harta noastră mondială, cu insigna „Școală”;
- viitorii piloți vă scriu direct de pe pagina dvs.;
- înscrierea este gratuită, fără abonament.

Platforma este tânără, iar primele școli tocmai s-au înscris: ați fi printre primele.

Înscrieți școala: {l}

Aveți întrebări sau sugestii? Răspundeți pur și simplu la acest e-mail.
""", "Fondator", "Dacă nu mai doriți mesaje de la noi, este suficient un răspuns."),
"cs": ("{n}: vaše dronová škola zdarma na AubePilot", """Dobrý den,

na {n} jsem narazil díky vašemu webu. Vedu AubePilot (https://pilot.aubeetoilee.com), celosvětovou platformu pro piloty dronů, a nyní ji otevíráme i školám.

Myšlenka je jednoduchá: shromáždit na jednom místě dronové školy ze všech zemí, aby vás lidé, kteří se chtějí naučit létat, našli, ať hledají odkudkoli.

- vaše škola získá vlastní veřejnou stránku: kurzy, město, jazyky, fotografie a web;
- objeví se na naší mapě světa s označením „Škola“;
- budoucí piloti vám píší přímo z vaší stránky;
- zápis je zdarma, bez předplatného.

Platforma je mladá a první školy se právě zaregistrovaly: byli byste mezi prvními.

Zaregistrovat školu: {l}

Máte dotaz nebo návrh? Stačí odpovědět na tento e-mail.
""", "Zakladatel", "Pokud si další zprávy nepřejete, stačí krátká odpověď."),
"sk": ("{n}: vaša dronová škola zadarmo na AubePilot", """Dobrý deň,

na {n} som narazil vďaka vášmu webu. Vediem AubePilot (https://pilot.aubeetoilee.com), celosvetovú platformu pre pilotov dronov, a teraz ju otvárame aj školám.

Myšlienka je jednoduchá: zhromaždiť na jednom mieste dronové školy zo všetkých krajín, aby vás ľudia, ktorí sa chcú naučiť lietať, našli, nech hľadajú odkiaľkoľvek.

- vaša škola získa vlastnú verejnú stránku: kurzy, mesto, jazyky, fotografie a web;
- objaví sa na našej mape sveta s označením „Škola“;
- budúci piloti vám píšu priamo z vašej stránky;
- zápis je zadarmo, bez predplatného.

Platforma je mladá a prvé školy sa práve zaregistrovali: boli by ste medzi prvými.

Zaregistrovať školu: {l}

Máte otázku alebo návrh? Stačí odpovedať na tento e-mail.
""", "Zakladateľ", "Ak si ďalšie správy neželáte, stačí krátka odpoveď."),
"hu": ("{n}: drónos iskolájuk ingyenesen az AubePiloton", """Jó napot kívánok!

A honlapjukon találtam rá a következőre: {n}. Az AubePilot (https://pilot.aubeetoilee.com) vezetője vagyok; ez egy világszintű platform drónpilótáknak, amelyet most az iskolák előtt is megnyitunk.

Az ötlet egyszerű: egy helyre gyűjteni minden ország drónos iskoláit, hogy akik meg szeretnének tanulni repülni, bárhonnan is keresnek, megtalálják Önöket.

- az iskolának saját nyilvános oldala lesz: képzések, város, nyelvek, fotók és honlap;
- megjelenik a világtérképünkön „Iskola” jelvénnyel;
- a leendő pilóták közvetlenül az oldalról írhatnak Önöknek;
- a megjelenés ingyenes, előfizetés nélkül.

A platform fiatal, az első iskolák most regisztráltak: Önök is az elsők között lennének.

Az iskola regisztrációja: {l}

Kérdés vagy javaslat esetén elég válaszolni erre a levélre.
""", "Alapító", "Ha nem szeretnének több üzenetet kapni tőlünk, elég egy rövid válasz."),
"vi": ("{n}: đăng trường dạy lái drone miễn phí trên AubePilot", """Xin chào,

Tôi biết đến {n} qua trang web của quý vị. Tôi điều hành AubePilot (https://pilot.aubeetoilee.com), nền tảng toàn cầu dành cho phi công drone, và hiện chúng tôi mở rộng cho các trường đào tạo.

Ý tưởng rất đơn giản: tập hợp các trường dạy lái drone của mọi quốc gia tại một nơi, để những người muốn học bay tìm thấy quý vị, dù họ tìm kiếm từ đâu.

- trường có trang công khai riêng: khóa học, thành phố, ngôn ngữ, hình ảnh và trang web;
- xuất hiện trên bản đồ thế giới của chúng tôi với huy hiệu "Trường";
- học viên tương lai nhắn tin trực tiếp cho quý vị từ trang đó;
- đăng ký miễn phí, không có phí thuê bao.

Nền tảng còn mới và những trường đầu tiên vừa đăng ký: quý vị sẽ là một trong những trường đầu tiên.

Đăng ký trường: {l}

Mọi câu hỏi hoặc góp ý, quý vị chỉ cần trả lời email này.
""", "Người sáng lập", "Nếu không muốn nhận thêm tin từ chúng tôi, quý vị chỉ cần trả lời email này."),
"fi": ("{n}: dronekoulunne maksutta AubePilotiin", """Hei,

löysin toimijan {n} verkkosivujenne kautta. Johdan AubePilotia (https://pilot.aubeetoilee.com), maailmanlaajuista alustaa dronelentäjille, ja avaamme sen nyt myös kouluille.

Ajatus on yksinkertainen: koota kaikkien maiden dronekoulut yhteen paikkaan, jotta lentämistä opettelevat löytävät teidät, mistä tahansa he hakevatkin.

- koulunne saa oman julkisen sivun: kurssit, kaupunki, kielet, kuvat ja verkkosivut;
- se näkyy maailmankartallamme Koulu-merkillä;
- tulevat lentäjät kirjoittavat teille suoraan sivultanne;
- näkyvyys on maksutonta, ilman tilausta.

Alusta on nuori, ja ensimmäiset koulut ovat juuri rekisteröityneet: olisitte ensimmäisten joukossa.

Rekisteröikää koulunne: {l}

Kysymyksiä tai ehdotuksia? Vastatkaa vain tähän viestiin.
""", "Perustaja", "Jos ette halua enää viestejämme, lyhyt vastaus riittää."),
}

def main():
    C = {c["site"]: c for c in json.load(open(sys.argv[1], encoding="utf-8"))}
    M, vus = [], set()
    for ligne in (open(sys.argv[3], encoding="utf-8").read() if len(sys.argv) > 3 else CHOIX).strip().splitlines():
        site, nom, pays, lang = ligne.split("|")
        c = C.get(site)
        if not c: print("absent du relevé :", site); continue
        if c["courriel"] in vus: continue
        vus.add(c["courriel"])
        l = f"https://pilot.aubeetoilee.com{'' if lang == 'fr' else '/' + lang}/inscription?role=pilot&kind=school&src=ecole-{pays.lower()}&pays={pays}"
        objet, corps, f, fin = T[lang]
        M.append(dict(courriel=c["courriel"], nom=nom, pays=pays, langue=lang, site=site, page=c["page"], objet=objet.format(n=nom),
                      corps=corps.format(n=nom, l=l) + "\n" + PIED.format(f=f) + fin, lien=l, envoye=False))
    # pays alternés : jamais dix courriels de suite au même pays
    par = {}
    for m in M: par.setdefault(m["pays"], []).append(m)
    ordre = []
    while any(par.values()):
        for p in list(par):
            if par[p]: ordre.append(par[p].pop(0))
    json.dump(dict(date=datetime.date.today().isoformat(), expediteur="coordination.aube@gmail.com", source="annuaire public, puis adresse lue sur le site de chaque école", messages=ordre, exclus=[]),
              open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(len(ordre), "messages,", len(par), "pays,", len({m["langue"] for m in ordre}), "langues")
main()
