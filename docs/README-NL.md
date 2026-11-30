# PowerClimate (NL)

[![HACS Integration](https://img.shields.io/badge/HACS-Integration-blue?logo=hacs)](https://github.com/hacs/integration)

Home Assistant custom integratie waarmee één virtuele thermostaat meerdere
warmtepompen samen laat werken en hun setpoints afstemt met temperatuur-offsets
per apparaat. De release notes staan in de [CHANGELOG](../CHANGELOG.md).

![PowerClimate op de integratiepagina van Home Assistant.](images/integration-page.png)

## Functies

- **Meerdere warmtepompen samen**: één virtuele thermostaat stuurt een optionele waterwarmtepomp en een willekeurig aantal luchtwarmtepompen (assists).
- **Offsets en grenzen**: onder- en bovenoffsets per apparaat voor verwarmen en koelen, en een globaal minimum en maximum setpoint.
- **Assists handmatig of automatisch aan/uit**: optionele timers en bescherming tegen pendelen.
- **Anti-pendel per warmtepomp**: een geleerde minimale setpoint-offset houdt de compressor draaiend in plaats van stoppen en weer starten.
- **Presets**: `none`, `boost`, `away`, `main only` en `supply advice`.
- **Doel volgen van thermostaat**: setpointwijzigingen op gekozen thermostaten (schema, app of knoppen) worden het doel van PowerClimate; alleen in die richting, en hun HVAC aan/uit wordt genegeerd.
- **Rol per warmtepomp**: *Gestuurd* (PowerClimate stuurt setpoints en standen) of *Alleen meten* (PowerClimate stuurt niets en gebruikt alleen de metingen).
- **Diagnostiek**: een modussensor per warmtepomp, temperatuurverloop, totaal vermogen en een diagnostiekdownload.
- **Standaard HA services**: PowerClimate stuurt bestaande `climate.*` entities via Home Assistant.

![De PowerClimate-thermostaat.](images/climate-more-info.png)

## Installatie

### HACS (aanbevolen)

1. Open in Home Assistant **HACS → Integraties → Custom repositories**.
2. Voeg de URL van de repository toe en kies **Categorie** **Integration**.
3. Zoek **PowerClimate** en installeer het.
4. Herstart Home Assistant.

Pre-releases (alfa- en bètaversies) biedt HACS alleen aan als je die voor PowerClimate inschakelt.

### Handmatig

Kopieer de map `custom_components/powerclimate/` naar `config/custom_components/` van je Home Assistant en herstart Home Assistant.

## Configuratie

1. Ga naar **Instellingen → Apparaten & diensten → Integratie toevoegen → PowerClimate**.
2. Geef de hub een naam en kies een of meer ruimtetemperatuursensoren; PowerClimate gebruikt het gemiddelde van de beschikbare waarden.
3. Kies optioneel thermostaten om **het doel van te volgen**. Wijzigt iemand het setpoint van zo'n thermostaat (schema, app of knoppen), dan wordt dat het doel van PowerClimate. Alleen numerieke setpointwijzigingen tellen; HVAC-moduswijzigingen van die thermostaten worden genegeerd, en PowerClimate schrijft zijn doel nooit terug.
4. Kies de warmtepompen: één optionele waterwarmtepomp (0 of 1) en nul of meer luchtwarmtepompen. Kies onder **Alleen meten** welke ervan PowerClimate alleen leest (zie [Rol van een warmtepomp](#rol-van-een-warmtepomp)).

   ![Water- en luchtwarmtepompen kiezen.](images/config-select-devices.png)

5. Stel elke warmtepomp op een eigen pagina in:
   - **Waterwarmtepomp**: vermogenssensor, water- (aanvoer)temperatuursensor, verwarmingsoffsets, of PowerClimate hem aan en uit mag zetten, en [kamerregeling](#kamerregeling-preset-comfort).
   - **Luchtwarmtepompen**: vermogenssensor, offsets voor verwarmen en koelen, of PowerClimate hem aan en uit mag zetten, en [kamerregeling](#kamerregeling-preset-comfort).
   - Een warmtepomp die **Alleen meten** is, vraagt alleen de sensoren.

   ![Een luchtwarmtepomp instellen.](images/config-air-device.png)

Offsets zijn relatief ten opzichte van de temperatuur die de warmtepomp zelf
meet. De onderste verwarmingsoffset loopt van −6 tot +3 °C en de bovenste van
−3 tot +6 °C (bij koelen hetzelfde). Stel de onderste verwarmingsoffset zo in
dat de warmtepomp bijna, maar niet helemaal stopt; met
[anti-pendel](#anti-pendel-compressor) aan tilt PowerClimate hem op waar nodig.
De bovenste verwarmingsoffset (**Maximale duw boven eigen temperatuur**)
begrenst hoe hard PowerClimate een warmtepomp duwt, in elke preset: een grote
duw kan een hybride warmtepomp te vroeg gas laten bijstoken (sommige, zoals
Quatt, hebben daar een eigen instelling voor), en een kleinere duw schiet
minder door.

### Rol van een warmtepomp

Elke warmtepomp heeft een rol, die je kiest waar je de warmtepompen kiest:

- **Gestuurd** (standaard): PowerClimate stuurt hem setpoints, en met
  aan/uit-regeling ook standen. Offsets, aan/uit-regeling, kamerregeling en de
  presets gelden.
- **Alleen meten** (gekozen onder *Alleen meten*): PowerClimate stuurt hem
  niets, in geen enkele preset (ook niet bij boost, away en comfort). Hij
  gebruikt alleen de metingen: de aanvoertemperatuur (voor de assist-conditie
  *water op of boven de drempel*), het vermogen en of hij draait. Zijn pagina
  vraagt alleen de sensoren, en zijn modussensor toont `observe`.

Een thermostaat waarvan je het doel volgt en die ook een van de warmtepompen
is, moet **Alleen meten** zijn: anders stuurt PowerClimate hem setpoints, en
een thermostaat met een schema ziet dat als een handmatige wijziging en verlaat
zijn schema. De keuze van de warmtepompen weigert die combinatie, en stelt
voor zo'n thermostaat Alleen meten voor.

Later wijzigen gaat via de knop **Configureren** van de hub: **Instellingen
wijzigen** (naam, ruimtesensoren, thermostaten om het doel van te volgen en
apparaten), **Geavanceerde opties** en **Experimenteel**.

![Het optiemenu.](images/options-menu.png)

## Regel-logica

### HVAC-modi

| Modus | Gedrag |
|-------|--------|
| **off** | PowerClimate stuurt geen setpoints. De waterwarmtepomp gaat uit als aan/uit-controle aan staat; assists blijven zoals ze zijn. |
| **heat** | De waterwarmtepomp (indien ingesteld) en de luchtassists verwarmen de ruimte naar het doel. |
| **cool** | De luchtassists koelen de ruimte naar het doel. De waterwarmtepomp gaat uit (als dat mag), want die kan niet koelen. |

### Waterwarmtepomp (optioneel)

- PowerClimate zet het setpoint van de waterwarmtepomp zolang die verwarmt: het ruimtedoel, begrensd tussen *apparaattemperatuur + onderoffset* en *apparaattemperatuur + bovenoffset* en het globale minimum en maximum.
- Met **PowerClimate mag het apparaat aan- en uitzetten** schakelt PowerClimate hem ook:
  - aan zodra er warmtevraag is (ruimte onder het doel), ruim voor de assists;
  - uit na aanhoudende doorschot: als de ruimte de duur van de assist-timer boven doel + `Maximale doorschot` blijft;
  - uit als PowerClimate uit gaat of op koelen gezet wordt.
- Zonder die optie verandert PowerClimate de HVAC-modus nooit; jij houdt de controle.
- De watertemperatuur wordt gevolgd als er een watersensor is ingesteld. PowerClimate houdt er ook een voortschrijdend gemiddelde van bij (ongeveer twee minuten) en negeert metingen die meer dan 5 K daarboven liggen tot 10 minuten lang; de assist-condities en de aanvoerregeling gebruiken die gemiddelde waarde. De climate-attributen tonen de gemeten waarde als `water_temperature` en de gemiddelde als `water_temperature_filtered`, met `water_spike` zolang een piek genegeerd wordt; beide zijn gevuld zodra de sensor een waarde heeft, ook als PowerClimate uit staat.

### Luchtwarmtepompen (assists, 0..n)

#### Handmatige controle (standaard)

- Jij bepaalt de HVAC-modus van elke assist. Staat een assist uit, dan laat PowerClimate hem met rust.
- Staat een assist aan, dan vergelijkt PowerClimate de ruimtetemperatuur met het doel:
  - **Minimaal** (ruimte op of boven het doel): setpoint = apparaattemperatuur + onderoffset.
  - **Setpoint** (ruimte onder het doel): setpoint = doel, begrensd tussen *apparaattemperatuur + onderoffset* en *apparaattemperatuur + bovenoffset*.

#### Automatische aan/uit-controle (optioneel)

- Zet **PowerClimate mag het apparaat aan- en uitzetten** aan voor een assist om PowerClimate zijn HVAC-modus te laten beheren.
- PowerClimate controleert condities en gebruikt timers (standaard 5 minuten) tegen pendelen:
  - **Aan-condities**:
    1. **ETA boven de aan-drempel** (standaard 60 minuten): de ruimte doet er langer over om het doel te halen.
    2. **Water op of boven de waterdrempel** (standaard 40 °C): de waterwarmtepomp draait warm. Dit gebruikt de gemiddelde watertemperatuur, zodat een korte piek (bijvoorbeeld een ketel die via dezelfde leiding warm water maakt) de assists niet aanzet.
    3. **Stilstand onder het doel**: temperatuurverloop ≤ 0 en de ruimte zit meer dan het stilstandverschil (0,5 °C) onder het doel. Als de [kamerregeling](#kamerregeling-preset-comfort) van de waterwarmtepomp draait, pas als de waterwarmtepomp niet harder kan.
  - **Uit-condities**:
    1. **ETA onder de uit-drempel** (standaard 15 minuten). Niet voor een assist waarvan de [kamerregeling](#kamerregeling-preset-comfort) draait: die pomp schakelt terug in plaats van uit.
    2. **Stilstand op het doel**: temperatuurverloop ≤ 0 en de ruimte zit binnen het stilstandverschil van het doel.
  - Zolang een conditie geldt loopt haar timer en wordt de tegenovergestelde timer gereset; geldt geen van beide, dan resetten ze allebei.
  - PowerClimate schakelt pas als een conditie de volle timerduur heeft gegolden.
- **Bescherming tegen pendelen**: PowerClimate zet een assist niet
  - uit voordat hij de *minimale AAN-tijd* aan stond (standaard 20 minuten);
  - aan voordat hij de *minimale UIT-tijd* uit stond (standaard 10 minuten).

  Dit geldt ook nadat je een assist met de hand hebt geschakeld.
- **Eén voor één**: met meerdere assists start PowerClimate de volgende pas als elke draaiende assist de *minimale AAN-tijd* aan staat. Is het tekort dan weg, dan blijft de volgende assist uit. Zolang een assist wacht, toont de warmtepompstatus `stagger` met de resterende seconden.
- De timerstatus wordt opgeslagen en overleeft een herstart van Home Assistant.
- Alle setpoints worden begrensd tussen het globale minimum en maximum, en binnen het minimum en maximum dat het apparaat zelf accepteert, voordat ze worden verstuurd.

## Preset-gedrag

| Preset | 💧 Waterwarmtepomp | 🌬️ Luchtwarmtepomp(en) |
|--------|-------------------|------------------------|
| **none** | Normale werking (volgt het ruimtedoel binnen zijn offsets) | Volgen het setpoint als ze aan staan; blijven ongemoeid als ze uit staan, tenzij aan/uit-controle aan staat |
| **boost** | Apparaattemperatuur + bovenoffset | Aangezet (met aan/uit-controle) en op apparaattemperatuur + bovenoffset gezet; bij koelen + onderoffset |
| **away** | Minimaal; het ruimtedoel zakt naar het minimum setpoint | Uitgezet (met aan/uit-controle), anders minimaal; bij koelen stijgt het ruimtedoel naar het maximum setpoint |
| **main only** | Zoals bij `none` | Alleen de hoofdwarmtepomp draait, zoals bij `none`; de andere worden uitgezet (met aan/uit-controle) en nooit aangezet, anders ongemoeid gelaten |
| **supply advice** | Stuurt de aanvoertemperatuur naar het advies van de aanvoeradviessensor door het kamersetpoint binnen de verwarmingsoffsets te verschuiven (zie hieronder); valt zonder advies terug op normale setpoint-logica | Normale assist-logica op basis van de warmtevraag |
| **comfort** | Met kamerregeling aan: [kamerregeling](#kamerregeling-preset-comfort) in plaats van setpoint volgen; anders zoals bij `none` | Hetzelfde per luchtwarmtepomp met kamerregeling aan (blijft bij het doel op laag vermogen draaien in plaats van minimaal); anders zoals bij `none` |

- **Main only** laat PowerClimate met één warmtepomp werken: de waterwarmtepomp, of de eerste luchtwarmtepomp als er geen waterwarmtepomp is. Met een waterwarmtepomp als hoofd koelt main only niet.
- **Supply advice** verschijnt zodra er onder **Configureren → Experimenteel** een aanvoeradviessensor is ingesteld; zie [Adviesbronnen](#adviesbronnen).
- **Comfort** verschijnt zodra een warmtepomp kamerregeling aan heeft. In de koelmodus gedraagt hij zich als `none`.
- Van **away** naar `none`, `main only`, `supply advice` of `comfort` gaan zet het vorige doel terug.

### Regellogica aanvoeradvies

Veel waterwarmtepompen worden via een kamerthermostaat aangestuurd: het setpoint
van hun climate-entity is een **kamer**setpoint en de warmtepomp kiest de
aanvoertemperatuur zelf. Een geadviseerde aanvoertemperatuur (bijvoorbeeld
35 °C) kan dus niet als setpoint worden gestuurd. PowerClimate verschuift daarom
het kamersetpoint zo dat de **gemeten** aanvoertemperatuur het advies volgt.

- **Fout**: geadviseerde aanvoertemperatuur − gemeten aanvoertemperatuur (de
  watertemperatuursensor van het water-apparaat).
- **PI-regelaar**: correctie = Kp · fout + integraal. Het setpoint van het
  water-apparaat wordt *apparaattemperatuur + correctie*.
- **Grenzen**: de correctie blijft binnen de onder- en bovenoffset voor
  verwarmen van het water-apparaat (standaard −0,3 / +1,5 °C) en het globale
  minimum en maximum.
- **Zonder sprong starten**: bij het kiezen van de preset (of na een herstart)
  begint de regeling bij het huidige setpoint van het apparaat.
- **Anti-windup**: de integraal groeit niet zolang de correctie in de richting
  van de fout tegen een grens staat.
- **Compressor stil**: onder het minimale compressorvermogen staat de integraal
  stil (de aanvoertemperatuur zegt dan niets over de geleverde warmte); het
  proportionele deel blijft reageren.
- **Doorschot**: staat de kamer boven doel + `Maximale doorschot`, dan gaat de
  correctie naar de onderste offset. De afschakeling van de waterwarmtepomp bij
  doorschot blijft los daarvan werken.
- **Geen advies**: is de adviessensor `unknown`/`unavailable` (sommige
  adviesbronnen melden dat als er geen warmte nodig is) of ontbreekt de
  aanvoermeting, dan geldt de normale setpoint-logica en houdt de regelaar zijn
  toestand vast.
- **Gemiddelde aanvoer**: de regelaar gebruikt een voortschrijdend gemiddelde
  van de aanvoertemperatuur (ongeveer twee minuten), zodat meetruis het
  setpoint niet bereikt.
- **Pieken**: een meting meer dan 5 K boven dat gemiddelde (bijvoorbeeld een
  ketel die via dezelfde leiding warm water maakt) houdt de laatste correctie
  vast tot de piek voorbij is; een sprong die langer dan 10 minuten duurt telt
  als echt.
- **Dode zone**: het setpoint verandert pas bij een verschil van minstens 0,2 °C.
- **Assistpompen** blijven de warmtevraag van de ruimte volgen; zij krijgen het
  advies nooit.
- De regelaar begint opnieuw bij elke wissel van preset of HVAC-modus.

De afstelling staat onder **Configureren → Experimenteel →
Aanvoertemperatuurregeling**. De sensor **Aanvoercorrectie** toont de
correctie, met het advies, de gemeten aanvoertemperatuur, de fout en het P- en
I-deel als attributen, zodat je de regelaar tijdens het afstellen in een
grafiek kunt volgen.

**Voorkom een terugkoppellus.** Rekent de adviesbron zijn advies uit met het
kamersetpoint van de thermostaat, dan ziet hij het setpoint dat PowerClimate
zelf verschuift: een hoger setpoint verhoogt het advies, en dat verhoogt het
setpoint weer. Laat de adviesbron in dat geval de sensor **Doeltemperatuur** van
PowerClimate als kamersetpoint gebruiken; die bevat altijd het kamerdoel dat jij
instelt.

**Andere regelaars.** Werkt er nog iets op hetzelfde advies (bijvoorbeeld een
begrenzing van geluidsniveau of vermogen van de compressor op dezelfde
aanvoerfout), dan tellen de correcties op. Houd PowerClimate de tragere van de
twee (een langere integratietijd) en let op het aantal compressorstarts.

### Adviesbronnen

PowerClimate berekent het advies niet zelf; elke sensor met een geadviseerde
aanvoertemperatuur in °C werkt:

- een integratie die een geadviseerde aanvoertemperatuur berekent, zoals een
  MPC- of stooklijnintegratie voor je warmtepomp;
- een eenvoudige **stooklijn** als template-sensor. Maak die aan via
  **Instellingen → Apparaten & diensten → Helpers → Helper aanmaken → Template →
  Template-sensor**, met eenheid `°C` en apparaatklasse *Temperatuur*. Dit
  voorbeeld geeft 50 °C bij −10 °C buiten en 30 °C bij 15 °C buiten, lineair
  daartussen en begrensd tot dat bereik:

  ```jinja
  {{ [[50 - 0.8 * (states('sensor.outdoor_temperature') | float + 10), 50] | min, 30] | max | round(1) }}
  ```

  Zet de beschikbaarheid op `{{ has_value('sensor.outdoor_temperature') }}`,
  zodat de preset terugvalt op normale setpoint-logica als de buitensensor
  ontbreekt. Gebruik een buitensensor die niet opwarmt door een draaiende
  buitenunit.

### Kamerregeling (preset comfort)

Zonder kamerregeling krijgt een warmtepomp het kamerdoel als setpoint, en
bepaalt zijn eigen thermostaat hoe hard hij werkt. Die thermostaat kan warmer
meten dan de kamersensoren van PowerClimate (de sensor van een airco zit hoog,
bij de warme lucht), en een klein maar aanhoudend tekort geeft hem nauwelijks
een afwijking om op te reageren: hij draait rustig terwijl de kamer onder het
doel blijft. Kamerregeling past het setpoint aan van elke warmtepomp die
meedoet, in de preset `comfort` (verwarmen):

- **Setpoint**: apparaattemperatuur + (kamerdoel − verwachte
  kamertemperatuur) + integraal. Het eerste deel geeft de kamerafwijking die
  PowerClimate meet één op één door.
- **Vooruitkijken** (vooruitkijktijd, standaard 30 minuten voor een
  luchtwarmtepomp, uit voor de waterwarmtepomp): de verwachte
  kamertemperatuur is de kamertemperatuur plus het huidige tempo over de
  vooruitkijktijd, hooguit 1 °C ernaast. Warmt de kamer snel op, dan neemt de
  regeling al terug en begint de integraal te krimpen voordat de kamer het
  doel haalt, zodat een duw uit een lange opwarming niet doorschiet. In een
  stabiele kamer zijn verwacht en gemeten gelijk en verandert er niets.
  Ongeveer de tijd die de kamer nodig heeft om op de warmtepomp te reageren;
  0 zet het uit.
- **Integraal**: groeit zolang de verwachte kamer onder het doel zit en krimpt
  zolang hij erboven zit, met de afwijking per integratietijd (standaard 30
  minuten voor de waterwarmtepomp, 10 minuten voor een luchtwarmtepomp). Een
  tekort van 0,3 °C voegt bij 30 minuten zo'n 0,6 °C per uur toe.
- **Grenzen**: de uitkomst blijft binnen de verwarmingsoffsets van het
  apparaat en het globale minimum/maximum. Staat het setpoint op de bovenste
  offset, dan groeit de integraal niet verder.
- **Doorschot**: boven doel + `Maximale doorschot` gaat het setpoint naar de
  onderste offset.
- **Start**: de integraal begint op nul, dus het eerste setpoint is de
  apparaattemperatuur plus de kamerafwijking; de regelaars starten opnieuw bij
  elke wissel van preset of HVAC-modus.
- **Herstart of herladen**: de integraal wordt bewaard (elke minuut en als de
  integratie stopt) en loopt door na een herstart van Home Assistant of het
  herladen van de integratie, bijvoorbeeld na het opslaan van de opties, als
  hij hooguit 30 minuten eerder is bewaard en de preset en het kamerdoel
  gelijk zijn. Anders begint hij op nul.
- **Dode zone**: het setpoint verandert pas bij een verschil van minstens
  0,2 °C.

Alleen voor de waterwarmtepomp:

- **Aanvoer op de drempel**: zodra de gemiddelde aanvoertemperatuur de
  watertemperatuurdrempel haalt (Geavanceerde opties, standaard 40 °C), groeit
  de integraal niet verder.
- **Assist-pompen verwarmen**: zolang een luchtwarmtepomp verwarmt, krimpt de
  integraal niet; een kamer boven het doel komt dan door de assist. Gaat de
  assist uit, dan houdt de waterwarmtepomp zijn duw vast.
- **Stilstaande kamer**: de assist-conditie *stilstand onder het doel* wacht
  tot de waterwarmtepomp niet harder kan (setpoint op de bovenste offset, of
  aanvoer op de drempel). De ETA- en watertemperatuurcondities veranderen niet.

Alleen voor luchtwarmtepompen:

- **Op vol vermogen**: blijft het vermogen van de pomp 2 minuten op zijn
  maximum, dan groeit de integraal niet verder: een hoger setpoint geeft geen
  extra warmte, en de opgebouwde duw zou later alleen weer moeten afbouwen.
  Afbouwen kan wel, en de kamerafwijking blijft doorwerken. Het maximum wordt
  geleerd: het vermogen dat de pomp vasthoudt terwijl de kamerregeling hem
  tot de bovenste offset duwt, direct verhoogd als de pomp meer blijkt te
  trekken en in zo'n uur verlaagd als hij daar minder blijft trekken. Het telt
  vanaf 95% daarvan en blijft bewaard bij een herstart. Zolang de pomp nog
  nooit zo hard is geduwd, begrenst alleen de bovenste offset de integraal.
  Vul **Vermogensgrens kamerregeling** in voor een vaste waarde.
- **Blijft in comfort**: de pomp blijft in comfort op het doel en terwijl
  zijn uit-timer loopt; hij valt niet meer terug naar minimaal. Zet
  [anti-pendel](#anti-pendel-compressor) aan om te voorkomen dat zijn
  compressor bij het doel stopt en weer start: de geleerde offset wordt dan
  de ondergrens van de kamerregeling, en de integraal neemt niet af zolang het
  setpoint op die ondergrens zit.
- **Start rustig**: het setpoint stijgt hooguit 0,1 °C per minuut (0,5 °C in
  5 minuten), vanaf de ondergrens. De integraal groeit niet zolang de
  opbouw het setpoint tegenhoudt. Een regeling die verdergaat met een
  bewaarde integraal bouwt op vanaf het huidige setpoint van de pomp.
- **Aan en uit met aan/uit-regeling**: de pomp gaat aan zodra de kamer onder
  het doel zit en niet opwarmt (zonder stilstandverschil), en gaat pas uit
  als de kamer 0,5 °C boven het doel zit. *ETA onder de uit-drempel* en
  *Stilstand op het doel* zetten hem niet uit. De timers en de minimale aan-
  en uit-tijd gelden nog wel. Zonder aan/uit-regeling zet niets de pomp uit;
  met een anti-pendel-ondergrens blijft hij dan zachtjes stoken, ook als de
  kamer warm is. Zet aan/uit-regeling dus aan voor een pomp in comfort.
- Heeft de pomp 5 minuten uit gestaan, dan begint zijn
  integraal opnieuw zodra hij weer comfort draait. Een kortere periode
  (bijvoorbeeld een sensor die bij het opstarten even wegvalt) laat de
  integraal staan.

**Gebruik het met een thermostaat die niemand met de hand bedient.** Het
setpoint dat de regeling stuurt, wijkt bewust af van het kamerdoel. Als
bewoners die thermostaat ook gebruiken (knoppen, app of schema), zien ze dat
setpoint, en kan de thermostaat zijn schema verlaten omdat hij de wijziging
als handmatig ziet. Houd de thermostaat die bewoners gebruiken gescheiden van
het apparaat dat de warmtepomp aanstuurt, of geef die warmtepomp de
[rol](#rol-van-een-warmtepomp) Alleen meten (de kamerregeling geldt dan niet
voor hem).

Zet het per warmtepomp aan onder **Configureren → Instellingen wijzigen**, in de
sectie **Regelgedrag** van de pagina van de warmtepomp (**Kamerregeling
(Comfort-preset)**, **Integratietijd kamerregeling** en **Vooruitkijktijd
kamerregeling**, en voor een luchtwarmtepomp **Vermogensgrens
kamerregeling**). Bij nieuwe warmtepompen staat het uit. De preset `comfort`
verschijnt zodra een warmtepomp het aan heeft. Elke warmtepomp heeft een
sensor **HPx kamercorrectie** met de correctie (setpoint min
apparaattemperatuur), en de afwijking, het P-, D- en I-deel, of het vermogen
op zijn maximum zit, het geleerde maximum en of de warmtepomp aan zijn grens
zit als attributen, zodat je de regelaar in een grafiek kunt volgen.

### Anti-pendel (compressor)

Een warmtepomp die aan staat maar zijn setpoint bereikt, zet zijn compressor
stil en start hem minuten later weer: hij pendelt. PowerClimate kan hem alleen
via het setpoint sturen, dus met **Anti-pendel** aan leert het per warmtepomp
een minimale offset en houdt het setpoint minstens zoveel boven de temperatuur
die de warmtepomp zelf meet, zodat de compressor in plaats daarvan langzaam
blijft draaien.

- De compressor telt als draaiend zolang de vermogenssensor minstens de
  **Anti-pendel: vermogensdrempel compressor** meet (standaard 100 W: boven
  standby, onder het laagste vermogen tijdens draaien). Twee minuten eronder
  is een stop.
- Een run korter dan 15 minuten verhoogt de minimale offset met 0,5 °C, tot
  hooguit 2 °C boven de onderste verwarmingsoffset en nooit boven de bovenste.
- Elke 2 uur onafgebroken draaien waarin de offset niet nodig was (het eigen
  setpoint van PowerClimate lag toch al boven de bodem) verlaagt hem weer een
  stap. Tijd waarin de bodem het setpoint vasthoudt telt niet: de pomp draaide
  alleen zo lang dankzij de bodem, en verlagen zou de korte cyclus terugbrengen. De geleerde offset blijft bewaard na een herstart.
- Alleen bij verwarmen, in elke preset behalve Boost. Hij staat opzij (en
  leert niets) zolang de kamer boven doel plus maximale overshoot is, zolang
  de warmtepomp niet verwarmt en wanneer PowerClimate hem uitzet. Een run die
  al liep toen het volgen begon (na een herstart) telt nooit.
- In de preset comfort is de geleerde offset ook de ondergrens van de
  kamerregeling.

Zonder aan/uit-controle blijft een warmtepomp met een verhoogde offset ook
zacht verwarmen als de kamer warm is, tot de kamer boven doel plus maximale
overshoot komt. De sensor HPx Mode toont `anti_cycle_min_offset`,
`compressor_running`, `compressor_last_run_minutes`,
`anti_cycle_short_cycles` en `anti_cycle_floor_holding`.

Zet het per warmtepomp aan in de sectie **Regelgedrag** van de pagina van de
warmtepomp. Bij nieuwe warmtepompen staat het uit.

## Geavanceerde opties

Stem PowerClimate af via **Instellingen → Apparaten & diensten → PowerClimate → Configureren → Geavanceerde opties**. Alle velden zijn optioneel; lege velden gebruiken de standaardwaarde. Wijzigingen werken direct.

![De geavanceerde opties.](images/options-advanced.png)

| Optie | Standaard | Bereik | Beschrijving |
|-------|-----------|--------|--------------|
| Minimumtemperatuur | 16,0 °C | 10–25 °C | Absoluut minimum setpoint dat naar een warmtepomp gaat |
| Maximumtemperatuur | 30,0 °C | 20–35 °C | Absoluut maximum setpoint dat naar een warmtepomp gaat |
| Maximale doorschot | 0,5 °C | 0–5 °C | Doorschot boven het doel waarna een waterwarmtepomp met aan/uit-controle uit mag |
| Duur assist-timer | 300 s | 60–900 s | Hoe lang een conditie moet gelden voordat PowerClimate schakelt |
| ETA-drempel inschakelen | 60 min | 5–600 min | Zet een assist aan als de ETA hierboven komt |
| ETA-drempel uitschakelen | 15 min | 1–120 min | Zet een assist uit als de ETA hieronder komt |
| Minimale AAN-tijd | 20 min | 0–180 min | Tegen pendelen: houd een assist minstens zo lang aan |
| Minimale UIT-tijd | 10 min | 0–180 min | Tegen pendelen: houd een assist minstens zo lang uit |
| Watertemperatuurdrempel | 40 °C | 30–55 °C | Zet een assist aan als het water deze temperatuur haalt |
| Temperatuurverschil voor stilstand | 0,5 °C | 0,1–2 °C | Temperatuurverschil voor stilstanddetectie |

Het minimum moet onder het maximum liggen, en de uit-drempel onder de aan-drempel.

## Experimentele opties

Onder **Configureren → Experimenteel**:

- **Aanvoeradviessensor**: een sensor met een geadviseerde aanvoertemperatuur. Als die is ingesteld, is de preset `supply advice` beschikbaar.
- **Aanvoertemperatuurregeling** (preset supply advice, verwarmen):

| Optie | Standaard | Bereik | Beschrijving |
|-------|-----------|--------|--------------|
| Proportionele versterking | 0,15 | 0,01–1,0 | Setpointwijziging in °C per °C aanvoerfout |
| Integratietijd | 45 min | 5–240 min | Tijd waarin de integraal één proportionele stap toevoegt; langer is rustiger |
| Minimaal compressorvermogen | 200 W | 0–2000 W | Onder dit vermogen van de waterwarmtepomp staat de integraal stil |

Kamerregeling staat nu op de pagina van elke warmtepomp; zie [Kamerregeling](#kamerregeling-preset-comfort).

## Standaard-offsets van apparaten

Nieuwe apparaten beginnen met deze offsets (gedefinieerd in `const.py`):

| Constante | Standaard | Beschrijving |
|-----------|-----------|--------------|
| `DEFAULT_LOWER_SETPOINT_OFFSET_HP1` | -0.3 | Waterwarmtepomp: offset in minimale modus. |
| `DEFAULT_UPPER_SETPOINT_OFFSET_HP1` | 1.5 | Waterwarmtepomp: bovengrens-offset. |
| `DEFAULT_LOWER_SETPOINT_OFFSET_ASSIST` | 0.0 | Luchtwarmtepomp, verwarmen: offset in minimale modus (ruimte op temperatuur). |
| `DEFAULT_UPPER_SETPOINT_OFFSET_ASSIST` | 4.0 | Luchtwarmtepomp, verwarmen: bovengrens bij het volgen van het ruimtedoel. |
| `DEFAULT_LOWER_SETPOINT_OFFSET_COOLING` | -4.0 | Luchtwarmtepomp, koelen: het sterkst koelen. |
| `DEFAULT_UPPER_SETPOINT_OFFSET_COOLING` | 0.0 | Luchtwarmtepomp, koelen: het minst koelen (minimaal). |

## Sensoren

Elke hub is een apparaat. Entity-ID's volgen de apparaatnaam, bijvoorbeeld
`sensor.powerclimate_temperatuurverloop`. De climate-entity heeft de volledige
systeemstatus (ruimte, ETA, status per warmtepomp, assist-timers,
aanvoerregeling) als attributen.

| Entity | Beschrijving |
|--------|--------------|
| **HPx modus** | Per warmtepomp: de modus waarin PowerClimate hem laat draaien (`off`, `minimal`, `setpoint`, `boost`, `supply_advice`, `comfort`), met zijn status als attributen: temperaturen, verloop, ETA, vermogen en, voor assists, de actieve conditie, timers en wat een schakeling blokkeert |
| Temperatuurverloop | Verandering van de ruimtetemperatuur (°C/u) |
| Waterverloop | Verandering van de aanvoerwatertemperatuur (°C/u) |
| Totaal vermogen | Som van de ingestelde vermogenssensoren |
| Doeltemperatuur | Het ruimtedoel van PowerClimate, voor integraties die alleen een sensor accepteren (geen diagnostische entity) |
| Aanvoercorrectie | Setpointcorrectie van de aanvoertemperatuurregeling, met de toestand als attributen |
| **HPx kamercorrectie** | Per warmtepomp: setpointcorrectie van zijn kamerregeling (setpoint min apparaattemperatuur), met de toestand als attributen; leeg buiten de preset comfort of als de warmtepomp niet meedoet |

![De entities van een PowerClimate-hub.](images/device-entities.png)

Er wordt een modussensor en een kamercorrectiesensor aangemaakt voor elke ingestelde warmtepomp. Het
temperatuurverloop gebruikt de helling tussen het oudste en nieuwste meetpunt
binnen een venster van 15 minuten, zoals de Derivative-helper van Home
Assistant.

**Diagnostiek downloaden** op de apparaatpagina van de hub geeft de
configuratie, de werkelijke instellingen, de coordinator-data, de
climate-status en de assist-timers.

## Warmtepomp-tips

Algemene tips (check altijd de handleiding van je apparaat):

- Luchtwarmtepompen: gebruik waar mogelijk de "heat shift" / °C-offset van de fabrikant om de minimale modus te stabiliseren, en stem daarna de onderoffset af zodat assists rustig stationair draaien als de ruimte op temperatuur is.
- Water-/hybride warmtepomp: zet bij een hybride de gasketel uit voor ruimteverwarming en begrens de aanvoertemperatuur eerst rond 45 °C voor een betere COP; stem af op je isolatie en afgiftesysteem.
