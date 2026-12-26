# Soukromí

Oznámení se vztahuje na web Terento, aplikaci macOS a webový instalátor. Nevyžadují účet. Mapy a záznamy zařízení zůstávají na vašem Macu nebo v prohlížeči; omezená diagnostika a statistiky popsané níže se sdílejí samostatně.

## Kontakt

Správce údajů: soukromá osoba. Přečtěte si [O Terento](/cs/about/) nebo napište na [privacy@terento.app](mailto:privacy@terento.app) ohledně svých údajů.

## Diagnostika aplikace

V aplikaci stažené z terento.app jsou dva proudy standardně zapnuté pro zlepšení spolehlivosti a kompatibility. Během instalace není volba sdílení. Každý proud vypnete v **Terento → Diagnostics** bez omezení aplikace. Zastaví se další sdílení a smaže jeho neodeslaná fronta. Odeslané zprávy nelze smazat v aplikaci; žádosti ohledně soukromí zašlete na kontakt výše.

- **Kompatibilita:** model a firmware hodinek, verze aplikace a macOS, poskytovatel/mapy, výsledek instalace a omezené technické údaje o chybách, a také krátké zprávy o průběhu připojení hodinek, kontroly modelu a načtení katalogu map a o tom, proč instalace nemohla začít, seskupené náhodným kódem vytvořeným při každém spuštění aplikace.
- **Kompatibilita, od verze 1.4.0:** také důvod, proč se hodinky nepřipojily nebo se nenačetl katalog map. Pokud jsou hodinky obsazené: které z těchto aplikací na Macu běží (Garmin Express nebo jeho služba na pozadí, OpenMTP, MacDroid, Android File Transfer, Image Capture) a zda macOS ukazuje, že hodinky drží jiný program; jiné aplikace se nehlásí. Pokud jsou hodinky připojené v režimu, který Terento nemůže použít: kód produktu USB, který označuje typ výrobku, nikoli vaše hodinky, a typ připojení USB. Pokud se katalog nenačetl: jeden důvod z pevného seznamu (katalog nedostupný nebo nekompatibilní, žádné připojení k internetu, vypršení časového limitu, chyba serveru, nečitelná odpověď).
- **Použití map:** poskytovatel, mapa/oblast, výsledek stažení či instalace, čas, build a náhodná ID operací/událostí. Vlastní importy `.img` jsou z tohoto proudu vyloučeny.

Zprávy neobsahují Garmin Unit IDs, hodnoty sériových čísel, účty, místní cesty, mapy ani surové protokoly. Jednotlivé zprávy jsou soukromé; zveřejňují se jen ověřené souhrnné výsledky kompatibility. Základem jsou oprávněné zájmy na spolehlivosti a pokrytí zařízení podle čl. 6 odst. 1 písm. f GDPR.

**Verze z Mac App Store.** Oba proudy jsou vypnuté, dokud se nerozhodnete sdílet. Po úspěšné instalaci nebo aktualizaci mapy se Terento zeptá, zda chcete sdílet výsledky instalace s Terento; nic není předvybráno. **Share** zapne oba proudy a sdílí i tuto instalaci nebo aktualizaci; **Don't share** ponechá oba vypnuté. Po **Not now** se nic nesdílí a Terento se zeptá ještě jednou po další úspěšné instalaci nebo aktualizaci, pak už ne. Verze do 1.2.2 včetně se ptají jen po instalaci, nabízejí jen **Share** a **Not now** a **Not now** zaznamenají jako nesdílení; od verze 1.3.0 se Terento zeptá ještě jednou, pokud jste v některé z těchto verzí odmítli. Volbu můžete kdykoli změnit v **Terento → Diagnostics**. U této verze je základem váš souhlas podle čl. 6 odst. 1 písm. a GDPR; jeho odvolání zastaví další sdílení a neovlivní to, co již bylo odesláno. Zprávy z této verze mají ve verzi aplikace označení App Store.

## Webový instalátor

Webový instalátor umožňuje instalovat mapy do hodinek z Google Chrome, Microsoft Edge, Opery nebo Brave na počítači, bez aplikace. Prohlížeč na vašem počítači přečte z hodinek, co potřebuje, například model, volné místo a mapy.

Když zvolíte mapu, server Terento ji stáhne od původního poskytovatele a předá ji vašemu prohlížeči. Kopie vzniká jen pro váš požadavek, nesdílí se a smaže se, jakmile ji prohlížeč má, nebo po dvou hodinách, pokud si ji nevyzvedne. Poskytovatel vidí server Terento, ne vás. Ke každé kopii server ukládá záznam o mapě (poskytovatel, mapa, oblast a vydání), její velikosti, kolik z ní dorazilo do prohlížeče, časech, výsledku a verzi webového instalátoru, bez údajů o vás, vašem prohlížeči nebo hodinkách. Tyto záznamy se uchovávají 24 měsíců.

Stránka posílá Terento o každém kroku krátké zprávy, které vás neidentifikují: zda lze tento prohlížeč použít, zda se hodinky připojily a jak skončila každá instalace, aktualizace nebo odebrání mapy. Obsahují:

- model hodinek, verzi jejich softwaru a kód modelu USB (stejný pro všechny hodinky daného modelu)
- operační systém a prohlížeč s jejich hlavní verzí
- verzi webového instalátoru, stejnou pro všechny uživatele
- poskytovatele, mapu, rozsah velikosti a zda šlo o novou instalaci, nebo aktualizaci
- krok, který selhal, pevný kód důvodu, standardní chybové kódy prohlížeče, našeho serveru nebo hodinek a dobu zápisu a kontroly
- náhodný kód vytvořený při každém otevření stránky, aby bylo možné spojit kroky jedné návštěvy

Nikdy neobsahují sériové číslo ani Unit ID hodinek, vaši IP adresu, názvy souborů, seznam map v hodinkách ani text chyb. IP adresa se používá v paměti serveru, aby se omezil počet požadavků z jednoho počítače; nezapisuje se do databáze a průběžně se maže, také při restartu serveru. Zprávy nám ukazují, které hodinky, systémy a prohlížeče fungují, a pomáhají opravovat chyby. Úspěšné i neúspěšné instalace a aktualizace map se také započítávají do statistik instalací Terento, spolu s těmi z aplikace; stránka [Kompatibilita](/cs/compatibility/) ukazuje, kolik úspěšných instalací proběhlo přes aplikaci a kolik přes webový instalátor. Základem jsou oprávněné zájmy podle čl. 6 odst. 1 písm. f GDPR. Stránka nemá přepínač; pro námitku nás kontaktujte. Jednotlivé zprávy jsou soukromé a uchovávají se 24 měsíců.

Některá data zůstávají ve vašem prohlížeči, ne na našem serveru: které mapy webový instalátor nainstaloval a do kterých hodinek, aby je později mohl bezpečně aktualizovat nebo odebrat, dočasná kopie mapy do dokončení instalace a zvolený jazyk. K rozpoznání hodinek ukládá jednosměrný kód vytvořený z údajů hodinek a náhodné hodnoty, ze kterého nelze zjistit sériové číslo. Vymazáním dat webu webového instalátoru v prohlížeči se to vše odstraní. Stejně jako zbytek webu načítá i stránka webového instalátoru statistiky webu Umami, popsané níže.

## Připojení webu a aplikace

Požadavky na web, webový instalátor, API, katalog a aktualizace mohou poskytovatelům hostingu a zabezpečení zpřístupnit IP adresu a metadata. V aplikaci se mapy stahují přímo od Freizeitkarte, OpenTopoMap, MapRando, BBBike, OSMapaPL, OpenFietsMap, Lucky Maps či T-MZ; pro tato připojení platí jejich pravidla soukromí. Kontrola při spuštění načítá informace o vydání, nikoli aplikaci. Verze z Mac App Store nekontroluje aktualizace; aktualizace dodává Apple. Stahování, aktualizace a hodnocení v App Store zpracovává Apple podle svých [zásad ochrany soukromí](https://www.apple.com/legal/privacy/). Apple poskytuje Terento statistiky stahování a jen pokud jste souhlasili se sdílením analytických dat s vývojáři aplikací, také zprávy o pádech a statistiky používání.

**Obrázek zařízení.** Když je připojeno zařízení Garmin, aplikace zobrazí obrázek jeho modelu. Aplikace stažená z terento.app načítá tento obrázek ze serveru Terento nebo z obrázkového serveru Garmin (`res.garmin.com`); u některých modelů nejprve otevře veřejnou produktovou stránku modelu na `garmin.com`, aby obrázek našla. Garmin přitom získá vaši IP adresu a běžné údaje požadavku, včetně názvu a verze aplikace, a z požadované adresy je zřejmé, kterého modelu se obrázek týká. Servery Garmin mohou nastavit soubory cookie; zůstávají ve vlastním úložišti aplikace a odesílají se pouze společnosti Garmin. Požadavek neobsahuje sériové číslo, Unit ID ani údaje o účtu či mapách. Obrázek se ukládá ve vašem Macu. Pro tato připojení platí [zásady ochrany soukromí společnosti Garmin](https://www.garmin.com/en-US/privacy/global/). Verze z Mac App Store až do 1.2.1 včetně neposílají společnosti Garmin žádné požadavky a zobrazují vlastní obrázek Terento; novější verze načítají obrázek stejně jako aplikace stažená z terento.app.

Připojení poskytují obsah, požadované funkce a ochranu před zneužitím. Bezpečnostní zpracování se opírá o oprávněné zájmy podle čl. 6 odst. 1 písm. f GDPR.

## Pomoc a veřejná hlášení

Pokud nám napíšete, obdržíme adresu, zprávu a přílohy pro odpověď a prošetření problému. Neposílejte mapy, přihlašovací údaje ani soukromé identifikátory zařízení. Podpora se opírá o oprávněné zájmy na vyřizování požadavků a údržbě aplikace.

GitHub issue je oddělené od automatické diagnostiky: sami jej zkontrolujete a odešlete; obsah a jméno účtu mohou být veřejné. Platí [pravidla GitHubu](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement). Dobrovolné příspěvky probíhají přes [Buy Me a Coffee](https://www.buymeacoffee.com/privacy-policy), které zpracovává platební údaje podle vlastních podmínek.

## Zprávy podpoře

Pokud aplikace nabízí odeslání zprávy podpoře Terento, zpráva se odešle jen tehdy, když se tak rozhodnete po zobrazení jejího obsahu. Obsahuje očištěné údaje o problému, které se používají i pro hlášení na GitHubu: verze aplikace a macOS, model a variantu hodinek, neúspěšný krok, kategorii a zprávu chyby, poskytovatele a oblast mapy a časové údaje, spolu s volitelným popisem. Neobsahuje sériová čísla, Unit IDs, účty, místní cesty, surové protokoly ani mapy; účet na GitHubu není potřeba. Do popisu neuvádějte osobní údaje. Od verze 1.3.0 to verze z Mac App Store nabízí po neúspěšné instalaci, dokud nesdílíte výsledky instalace.

Zprávy podpoře slouží jen k diagnostice nahlášeného problému, nepoužívají se pro statistiky a uchovávají se 12 měsíců. Přístup má správa projektu, která vidí zprávu spolu s diagnostikou téže instalace nebo aktualizace, aby problém prošetřila. Vaše IP adresa se používá v paměti serveru k omezení opakovaného odesílání; neukládá se se zprávou ani do databáze a průběžně se maže, také při restartu serveru. Základem jsou oprávněné zájmy na vyřízení vašeho požadavku a údržbě aplikace podle čl. 6 odst. 1 písm. f GDPR.

## Statistiky a úložiště prohlížeče

Umami se načítá všem návštěvníkům pro měření zobrazení, kliknutí, porovnání stylů map, stažení a kroků webového instalátoru (kontrola prohlížeče, připojení hodinek, výsledek instalace), bez údajů o vašich hodinkách nebo mapách v nich. Měří také rychlost načítání stránek a zaznamenává chyby ve skriptech webu; názvy místních složek, e-mailové adresy, sériová čísla a další identifikátory se před odesláním z podrobností chyby odstraní. Nepoužívá sledovací cookies. Může zpracovávat URL stránky a odkazujícího webu, prohlížeč, systém, zařízení a přibližnou polohu. UTM v odkazech popisují zdroje kampaní. Terento je předává v URL bez ukládání kampaní do prohlížeče. Statistiky slouží zlepšování webu a měření kampaní na základě oprávněných zájmů, čl. 6 odst. 1 písm. f GDPR. Na webu není analytický souhlasový banner ani přepínač; pro námitku nás kontaktujte. Statistiky webu jsou oddělené od nastavení diagnostiky aplikace.

Vybraný jazyk se ukládá jako `terento-language` do místního úložiště. Tato vyžádaná preference je oddělena od analytiky. Cloudflare může podle nastavení ochrany používat bezpečnostní cookies.

## Příjemci a uchovávání

Web, webový instalátor, API a databáze využívají Hostinger; Cloudflare poskytuje a chrání provoz. Umami běží na `stats.enduristas.lt`. Podrobnosti poskytovatelů: [Cloudflare](https://www.cloudflare.com/privacypolicy/) a [Hostinger](https://www.hostinger.com/legal/privacy-policy). Konfigurace mohou zahrnovat zpracování mimo EHP; kontaktujte nás pro platná opatření.

Pravidlo uchovávání odeslané diagnostiky a zpráv webového instalátoru je 24 měsíců. Přístup má správa projektu. Šifrované zálohy databáze API a konfigurace serveru se uchovávají až 14 dní na samostatném zařízení pod kontrolou projektu. Korespondence podpory se uchovává po dobu potřebnou k vyřízení žádosti, souvisejících sporů nebo právních povinností. Zeptejte se na další lhůty konkrétních služeb nebo zprávu.

## Vaše volby a práva

Můžete žádat přístup, opravu, výmaz či omezení a vznést námitku proti zpracování založenému na oprávněných zájmech. Přenositelnost platí při splnění zákonných podmínek.

Kontaktujte [privacy@terento.app](mailto:privacy@terento.app). Běžně odpovíme do měsíce a případné zákonné prodloužení vysvětlíme. Zprávy nejsou spojeny s účtem ani přímým identifikátorem zařízení; k nalezení vaší zprávy můžeme potřebovat další údaje. Stížnost můžete podat u [litevského úřadu VDAI](https://vdai.lrv.lt/) nebo jiného příslušného dozorového úřadu.

## Technická diagnostická pole

Kompatibilita může zahrnovat očištěný název modelu MTP, USB VID/PID, transport, kategorii zdroje identity (nikdy hodnotu identifikátoru), vydání map, čas, náhodná ID, fázi selhání, povolené chybové kódy, stav zápisu/úklidu a hrubý průběh. Vlastní importy používají obecná označení zdroje. Žádný proud neposílá manifesty, ID objektů MTP, hashe map ani nefiltrované chyby.

Zprávy mohou navíc obsahovat původní popis modelu z XML (nejvýše 160 znaků) a produktový kód modelu (nejvýše 64 písmen ASCII, číslic nebo spojovníků). Tyto údaje označují model výrobku, nikoli jednotlivé hodinky. Celé dokumenty XML, Unit ID a sériová čísla jsou vyloučeny. Přiřazení kódů modelů a opravy správce se ukládají odděleně od původní zprávy.

Aktualizováno: 27. prosince 2026.
