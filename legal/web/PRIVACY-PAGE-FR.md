# Confidentialité

Cet avis concerne le site Terento, l’application macOS et l’installateur web. Aucun compte n’est nécessaire. Vos cartes et données d’appareil restent sur votre Mac ou dans votre navigateur ; les diagnostics et statistiques limités décrits ci-dessous sont transmis séparément.

## Contact

Responsable du traitement : particulier. Consultez [À propos de Terento](/fr/about/) ou contactez [privacy@terento.app](mailto:privacy@terento.app) au sujet de vos données.

## Diagnostics de l’application

Dans l’application téléchargée depuis terento.app, deux flux sont activés par défaut pour améliorer la fiabilité et la compatibilité. Il n’y a pas de choix de partage pendant l’installation. Désactivez chaque flux dans **Terento → Diagnostics** sans limiter l’application. Cela arrête les futurs envois et vide la file correspondante non envoyée. Les rapports transmis ne peuvent pas être supprimés depuis l’application ; utilisez le contact ci-dessus pour vos demandes.

- **Compatibilité :** modèle et micrologiciel de la montre, versions de l’application et de macOS, fournisseur/cartes sélectionnés, résultat et informations techniques limitées sur les erreurs, ainsi que de brèves notes sur le déroulement de la connexion de la montre, de la vérification de son modèle et du chargement du catalogue, et sur la raison pour laquelle une installation n’a pas pu démarrer, regroupées par un code aléatoire créé à chaque lancement de l’application.
- **Compatibilité, à partir de la version 1.4.0 :** aussi la raison pour laquelle la montre ne s’est pas connectée ou le catalogue de cartes ne s’est pas chargé. Si la montre est occupée : lesquelles de ces applications sont en cours d’exécution sur votre Mac (Garmin Express ou son service en arrière-plan, OpenMTP, MacDroid, Android File Transfer, Image Capture) et si macOS indique qu’un programme occupe la montre ; aucune autre application n’est signalée. Si la montre est connectée dans un mode que Terento ne peut pas utiliser : le code produit USB, qui désigne un type de produit et non votre montre, et le type de connexion USB. Si le catalogue ne s’est pas chargé : une raison tirée d’une liste fixe (catalogue indisponible ou incompatible, pas de connexion internet, délai dépassé, erreur du serveur, réponse illisible).
- **Utilisation des cartes :** fournisseur, carte/région, résultat du téléchargement ou de l’installation, heure, build et identifiants aléatoires d’opération/événement. Les imports `.img` personnels sont exclus.

Les rapports excluent les Garmin Unit IDs, valeurs de numéros de série, comptes, chemins locaux, cartes et journaux bruts. Les rapports individuels sont privés ; seuls des résultats agrégés de compatibilité vérifiés sont publiés. Le fondement est l’intérêt légitime à améliorer la fiabilité et la couverture des appareils, selon l’article 6(1)(f) du RGPD.

**Version Mac App Store.** Les deux flux sont désactivés tant que vous n’avez pas choisi de partager. Après une installation ou une mise à jour de carte réussie, Terento demande si vous souhaitez partager les résultats d’installation avec Terento ; rien n’est présélectionné. **Share** active les deux flux et partage aussi cette installation ou mise à jour ; **Don't share** les laisse désactivés. Après **Not now**, rien n’est partagé et Terento repose la question une seule fois après la prochaine installation ou mise à jour réussie, puis plus jamais. Les versions jusqu’à 1.2.2 incluse ne posent la question qu’après une installation, proposent seulement **Share** et **Not now**, et enregistrent **Not now** comme un refus de partager ; à partir de la 1.3.0, Terento repose la question une fois si vous avez refusé dans l’une de ces versions. Vous pouvez modifier ce choix à tout moment dans **Terento → Diagnostics**. Pour cette version, le fondement est votre consentement, selon l’article 6(1)(a) du RGPD ; le retirer arrête les envois futurs sans affecter ceux déjà effectués. Ses rapports portent une mention App Store dans la version de l’application.

## Installateur web

L’installateur web permet d’installer des cartes sur votre montre depuis Google Chrome, Microsoft Edge, Opera ou Brave sur un ordinateur, sans l’application. Le navigateur lit sur votre ordinateur ce dont il a besoin, comme le modèle de la montre, l’espace libre et les cartes.

Quand vous choisissez une carte, le serveur de Terento la télécharge depuis le fournisseur d’origine et la transmet à votre navigateur. Cette copie est faite pour votre seule demande, n’est pas partagée et est supprimée dès que votre navigateur l’a reçue, ou après deux heures si elle n’est pas récupérée. Le fournisseur voit le serveur de Terento, pas vous. Pour chaque copie, le serveur conserve un enregistrement de la carte (fournisseur, carte, région et version), de sa taille, de la part reçue par votre navigateur, des horaires, du résultat et de la version de l’installateur web, sans rien sur vous, votre navigateur ou votre montre. Ces enregistrements sont conservés 24 mois.

La page envoie à Terento, à chaque étape, de courtes notes qui ne vous identifient pas : si ce navigateur peut être utilisé, si la montre s’est connectée et comment chaque installation, mise à jour ou suppression de carte s’est terminée. Elles contiennent :

- le modèle de la montre, sa version logicielle et son code de modèle USB (identique pour toutes les montres de ce modèle)
- le système d’exploitation et le navigateur, avec leur version principale
- la version de l’installateur web, la même pour tous ses utilisateurs
- le fournisseur, la carte, sa tranche de taille et s’il s’agit d’une nouvelle installation ou d’une mise à jour
- l’étape en échec, un code de motif fixe, des codes d’erreur standard du navigateur, de notre serveur ou de la montre, et la durée d’écriture et de vérification
- un code aléatoire créé à chaque ouverture de la page, pour regrouper les étapes d’une même visite

Elles ne contiennent jamais le numéro de série ou l’Unit ID de votre montre, votre adresse IP, des noms de fichiers, la liste des cartes de votre montre ni de texte d’erreur. Votre adresse IP est utilisée dans la mémoire du serveur pour limiter le nombre de requêtes d’un même ordinateur ; elle n’est pas écrite dans la base de données et est effacée régulièrement ainsi qu’au redémarrage du serveur. Ces notes nous montrent quelles montres et quels systèmes et navigateurs fonctionnent et nous aident à corriger les échecs. Les installations et mises à jour de cartes, réussies ou échouées, sont aussi comptées dans les statistiques d’installation de Terento, avec celles faites depuis l’application ; la page [Compatibilité](/fr/compatibility/) indique combien d’installations réussies ont été faites avec l’application et avec l’installateur web. La base est l’intérêt légitime selon l’article 6(1)(f) du RGPD. La page n’a pas d’interrupteur ; contactez-nous pour vous opposer. Les notes individuelles sont privées et conservées 24 mois.

Certaines données restent dans votre navigateur, pas sur notre serveur : les cartes installées par l’installateur web et sur quelle montre, pour pouvoir les mettre à jour ou les supprimer en toute sécurité, une copie temporaire d’une carte jusqu’à son installation et la langue choisie. Pour reconnaître la montre, il enregistre un code à sens unique tiré des données de la montre et d’une valeur aléatoire, qui ne permet pas de retrouver le numéro de série. Effacer dans votre navigateur les données du site de l’installateur web supprime tout cela. Comme le reste du site, la page de l’installateur web charge aussi les statistiques du site Umami, décrites ci-dessous.

## Connexions du site et de l’application

Les requêtes au site, à l’installateur web, à l’API, au catalogue et aux mises à jour peuvent communiquer votre adresse IP et des métadonnées aux hébergeurs et services de sécurité. Dans l’application, les cartes du catalogue sont téléchargées directement depuis Freizeitkarte, OpenTopoMap, MapRando, BBBike, OSMapaPL, OpenFietsMap, Lucky Maps ou T-MZ ; leurs règles de confidentialité s’appliquent à ces connexions. La vérification au démarrage récupère des informations de version, pas l’application. La version Mac App Store n’a pas de vérification des mises à jour ; Apple fournit ses mises à jour. Apple traite les téléchargements, mises à jour et évaluations de l’App Store selon sa [politique de confidentialité](https://www.apple.com/legal/privacy/). Apple fournit à Terento des statistiques de téléchargement et, seulement si vous avez accepté de partager les données d’analyse avec les développeurs d’apps, des rapports de plantage et des statistiques d’utilisation.

**Image de l’appareil.** Lorsqu’un appareil Garmin est connecté, l’application affiche une image de son modèle. L’application téléchargée depuis terento.app charge cette image depuis le serveur de Terento ou depuis le serveur d’images de Garmin (`res.garmin.com`) ; pour certains modèles, elle ouvre d’abord la page produit publique du modèle sur `garmin.com` pour trouver l’image. Garmin reçoit alors votre adresse IP et les informations habituelles de la requête, dont le nom et la version de l’application ; l’adresse demandée indique le modèle concerné. Les serveurs de Garmin peuvent déposer des cookies ; ils restent dans le stockage propre à l’application et ne sont envoyés qu’à Garmin. La requête ne contient ni numéro de série, ni Unit ID, ni informations de compte ou de cartes. L’image est conservée sur votre Mac. La [politique de confidentialité de Garmin](https://www.garmin.com/en-US/privacy/global/) s’applique à ces connexions. Les versions Mac App Store jusqu’à la 1.2.1 incluse n’envoient aucune requête à Garmin et affichent une image propre à Terento ; les versions plus récentes chargent l’image comme l’application téléchargée depuis terento.app.

Ces connexions fournissent le contenu et les fonctions demandées et protègent contre les abus. Le traitement de sécurité repose sur l’intérêt légitime selon l’article 6(1)(f) du RGPD.

## Assistance et signalements publics

Si vous nous écrivez, nous recevons votre adresse, message et pièces jointes pour répondre et examiner le problème. N’envoyez pas de cartes, d’identifiants de connexion ou d’identifiants privés d’appareil. L’assistance repose sur l’intérêt légitime à répondre aux demandes et maintenir l’application.

Un ticket GitHub est distinct des diagnostics automatiques : vous le vérifiez et l’envoyez ; son contenu et votre nom de compte peuvent être publics. La [politique de GitHub](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement) s’applique. Les dons facultatifs passent par [Buy Me a Coffee](https://www.buymeacoffee.com/privacy-policy), qui traite les données de paiement selon ses conditions.

## Rapports d’assistance

Lorsque l’application propose d’envoyer un rapport d’assistance à Terento, le rapport n’est envoyé que si vous choisissez de l’envoyer, après en avoir vu le contenu. Il contient les détails nettoyés également utilisés pour les rapports GitHub : versions de l’application et de macOS, modèle et variante de la montre, étape en échec, catégorie et message d’erreur, fournisseur et région de la carte, durées, ainsi que la description que vous ajoutez. Il exclut les numéros de série, Unit IDs, comptes, chemins locaux, journaux bruts et cartes ; aucun compte GitHub n’est nécessaire. N’indiquez pas de données personnelles dans la description. À partir de la version 1.3.0, la version Mac App Store le propose après une installation échouée, tant que vous ne partagez pas les résultats d’installation.

Les rapports d’assistance servent uniquement à diagnostiquer le problème signalé, ne sont pas utilisés pour les statistiques et sont conservés 12 mois. L’accès est réservé à l’administration du projet, qui voit un rapport avec les diagnostics de la même installation ou mise à jour pour étudier le problème. Votre adresse IP est utilisée dans la mémoire du serveur pour limiter les envois répétés ; elle n’est enregistrée ni avec le rapport ni dans la base de données, et est effacée régulièrement ainsi qu’au redémarrage du serveur. Le fondement est l’intérêt légitime à répondre à votre demande et maintenir l’application, selon l’article 6(1)(f) du RGPD.

## Statistiques et stockage du navigateur

Umami est chargé pour tous les visiteurs pour mesurer les pages vues, clics, comparaisons de styles de carte, téléchargements et les étapes de l’installateur web (vérification du navigateur, montre connectée, résultat de l’installation), sans détails sur votre montre ni sur ses cartes. Il mesure aussi la vitesse de chargement des pages et enregistre les erreurs des scripts du site ; les noms de dossiers locaux, adresses e-mail, numéros de série et autres identifiants sont retirés des détails d’erreur avant l’envoi. Il n’utilise pas de cookies de suivi. Il peut traiter les URL de page/provenance, navigateur, système, appareil et localisation approximative. Les valeurs UTM des liens décrivent les sources de campagne. Terento les transmet dans les URL sans stocker les campagnes dans votre navigateur. Les statistiques servent à améliorer le site et mesurer les campagnes sur la base de l’intérêt légitime, article 6(1)(f) du RGPD. Il n’y a ni bandeau de consentement analytique ni interrupteur sur le site ; contactez-nous pour vous opposer. Ces statistiques sont distinctes des réglages de diagnostic de l’app.

Une langue choisie est mémorisée sous `terento-language` dans le stockage local. Cette préférence demandée est distincte de l’analytique. Cloudflare peut utiliser des cookies de sécurité selon ses réglages.

## Destinataires et conservation

Le site, l’installateur web, l’API et la base de données utilisent Hostinger ; Cloudflare assure la diffusion et la protection du trafic. Umami fonctionne à `stats.enduristas.lt`. Consultez [Cloudflare](https://www.cloudflare.com/privacypolicy/) et [Hostinger](https://www.hostinger.com/legal/privacy-policy) pour leurs traitements. Les configurations peuvent impliquer des traitements hors EEE ; contactez-nous pour les modalités applicables.

La politique de conservation des diagnostics transmis et des notes de l’installateur web est de 24 mois. L’accès est réservé à l’administration du projet. Des sauvegardes chiffrées de la base de données de l’API et de la configuration du serveur sont conservées jusqu’à 14 jours sur un équipement distinct contrôlé par le projet. Les échanges d’assistance sont conservés tant que nécessaires au traitement de la demande, des litiges associés ou des obligations légales. Contactez-nous au sujet d’autres durées propres aux services ou d’un rapport précis.

## Vos choix et droits

Vous pouvez demander accès, rectification, effacement ou limitation et vous opposer aux traitements fondés sur l’intérêt légitime. La portabilité s’applique lorsque ses conditions légales sont réunies.

Écrivez à [privacy@terento.app](mailto:privacy@terento.app). Nous répondons normalement sous un mois et expliquons toute prolongation légale. Les rapports ne sont pas liés à un compte ou identifiant direct d’appareil ; des précisions peuvent être nécessaires pour retrouver le vôtre. Vous pouvez saisir l’[autorité lituanienne VDAI](https://vdai.lrv.lt/) ou une autre autorité compétente.

## Champs techniques des diagnostics

La compatibilité peut aussi inclure un libellé MTP nettoyé, USB VID/PID, transport, catégorie de source d’identité (jamais sa valeur), versions des cartes, horodatages, identifiants aléatoires, étape d’échec, codes d’erreur autorisés, état d’écriture/nettoyage et progression approximative. Les imports personnels utilisent des catégories générales. Aucun flux n’envoie de manifestes, identifiants d’objets MTP, empreintes de cartes ou erreurs non filtrées.

Les rapports peuvent aussi contenir la description originale du modèle XML (160 caractères maximum) et son code produit (64 lettres ASCII, chiffres ou traits d’union maximum). Ces données désignent un modèle, pas une montre individuelle. Les documents XML complets, Unit IDs et numéros de série sont exclus. Les correspondances des codes et les corrections administratives sont conservées séparément du rapport original.

Mise à jour : 27 décembre 2026.
