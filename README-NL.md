# PowerClimate (NL)

[![HACS Integration](https://img.shields.io/badge/HACS-Integration-blue?logo=hacs)](https://github.com/hacs/integration)

Home Assistant custom integratie waarmee één virtuele thermostaat meerdere
warmtepompen samen laat werken: een optionele waterwarmtepomp plus een
willekeurig aantal lucht- (assist) warmtepompen. PowerClimate stemt hun
setpoints af met temperatuur-offsets per apparaat en kan assists zelf aan- en
uitzetten.

Niet gelieerd aan Home Assistant.

![PowerClimate op de integratiepagina van Home Assistant, met een hub per geconfigureerde ruimte of installatie.](docs/images/integration-page.png)

## Functies

- **Meerdere warmtepompen samen**: één virtuele thermostaat stuurt een optionele waterwarmtepomp en een willekeurig aantal luchtwarmtepompen (assists).
- **Offsets en grenzen per apparaat**: aparte onder- en bovenoffsets voor verwarmen en koelen per apparaat, plus een globaal minimum en maximum setpoint.
- **Verwarmen en koelen**: luchtwarmtepompen die kunnen koelen doen mee in de koelmodus; de waterwarmtepomp doet niet mee met koelen.
- **Assists handmatig of automatisch**: jij bepaalt wanneer assists draaien, of PowerClimate zet ze aan en uit met timers en bescherming tegen pendelen.
- **Anti-pendel per warmtepomp**: optioneel leert PowerClimate hoe ver het setpoint van een warmtepomp boven zijn eigen temperatuur moet blijven, zodat de compressor blijft draaien in plaats van stoppen en weer starten.
- **Presets**: `none`, `boost`, `away`, `main only` (alleen de hoofdwarmtepomp) , `supply advice` (stuur de aanvoertemperatuur van de waterwarmtepomp naar een advieswaarde) en `comfort` (warmtepompen duwen harder zolang de kamer onder het doel blijft).
- **Thermostaat-mirroring**: setpointwijzigingen op gekozen thermostaten worden naar PowerClimate gekopieerd.
- **Diagnostiek**: een modussensor per warmtepomp, temperatuurverloop van ruimte en water, totaal vermogen en een diagnostiekdownload.
- **Alleen standaard services**: PowerClimate stuurt je bestaande `climate.*` entities via Home Assistant.

![De PowerClimate-thermostaat met HVAC-modus en preset.](docs/images/climate-more-info.png)

## Installatie

### HACS (aanbevolen)

1. Open in Home Assistant **HACS → Integraties → Custom repositories**.
2. Voeg de URL van deze repository toe en kies **Categorie** **Integration**.
3. Zoek **PowerClimate** en installeer het.
4. Herstart Home Assistant.

Pre-releases (alfa- en bètaversies) biedt HACS alleen aan als je die voor PowerClimate inschakelt.

### Handmatig

Kopieer `custom_components/powerclimate/` naar `config/custom_components/` van je Home Assistant en herstart Home Assistant.

## Setup

1. Ga naar **Instellingen → Apparaten & diensten → Integratie toevoegen → PowerClimate**.
2. Geef de hub een naam en kies een of meer ruimtetemperatuursensoren (PowerClimate gebruikt het gemiddelde van de beschikbare waarden).
3. Kies optioneel thermostaten om te mirroren. Alleen hun setpointwijzigingen worden naar PowerClimate gekopieerd; een gemirrorde thermostaat uitzetten zet PowerClimate niet uit.
4. Kies een optionele waterwarmtepomp (0 of 1) en nul of meer luchtwarmtepompen. Vink op de volgende pagina elke warmtepomp aan die PowerClimate alleen uitleest (**Alleen uitlezen**): die krijgt niets van PowerClimate, alleen zijn metingen worden gebruikt, bijvoorbeeld een thermostaat waarvan mensen het schema gebruiken. Een thermostaat waarvan je het doel volgt staat al aangevinkt.

   ![Water- en luchtwarmtepompen kiezen.](docs/images/config-select-devices.png)

5. Stel elke warmtepomp op een eigen pagina in: vermogenssensor, watertemperatuursensor (waterwarmtepomp), een optionele eigen temperatuursensor, offsets voor verwarmen en koelen, en of PowerClimate hem aan en uit mag zetten.

   ![Een luchtwarmtepomp instellen.](docs/images/config-air-device.png)

De **eigen temperatuursensor** is optioneel. Laat je hem leeg, dan gebruikt PowerClimate de temperatuur die de climate-entiteit van de warmtepomp meldt. Vul je hem in, dan vervangt die sensor die temperatuur als eigen temperatuur van de warmtepomp: de basis voor zijn offsets, anti-pendel en kamerregeling. Gebruik dit als de warmtepomp regelt op een temperatuur die zijn climate-entiteit niet laat zien, bijvoorbeeld de retourlucht van een airco die 1–2 °C boven de kamer ligt. Zo'n sensor meldt soms hele graden die elke paar seconden heen en weer springen: PowerClimate volgt elke wijziging en gebruikt bij verwarmen de hoogste waarde van de laatste 5 minuten (bij koelen de laagste), zodat het setpoint boven de pieken blijft waarop de unit zou stoppen. Zolang de sensor niet beschikbaar is, wordt de temperatuur van de climate-entiteit gebruikt.

Stel de onderste verwarmingsoffset zo in dat de warmtepomp bijna, maar niet helemaal stopt: met −3 °C is het setpoint minstens 17 °C als de warmtepomp zelf 20 °C meet.

Later wijzigen kan via de knop **Configureren** van de hub: setup en apparaten aanpassen, de geavanceerde opties afstellen of het experimentele aanvoeradvies instellen.

![Het optiemenu van een PowerClimate-hub.](docs/images/options-menu.png)

## Presets

| Preset | Waterwarmtepomp | Luchtwarmtepomp(en) |
|--------|-----------------|---------------------|
| **none** | Volgt het ruimtedoel binnen zijn offsets | Volgen het ruimtedoel als ze aan staan; blijven ongemoeid als ze uit staan (tenzij PowerClimate ze mag schakelen) |
| **boost** | Huidige temperatuur + bovenoffset | Aangezet (als dat mag) en op huidige temperatuur + bovenoffset gezet (koelen: + onderoffset) |
| **away** | Minimaal (huidige temperatuur + onderoffset); het ruimtedoel zakt naar het minimum setpoint | Uitgezet als dat mag, anders minimaal; in de koelmodus stijgt het ruimtedoel naar het maximum setpoint |
| **main only** | Zoals bij `none` | Alleen de hoofdwarmtepomp draait (de eerste luchtwarmtepomp als er geen waterwarmtepomp is); de andere worden uitgezet als dat mag, anders ongemoeid gelaten |
| **supply advice** | Het setpoint wordt zo gestuurd dat de gemeten aanvoertemperatuur een adviessensor volgt | Zoals bij `none` |
| **comfort** | Met kamerregeling: apparaattemperatuur + kamerafwijking + een integraal die groeit zolang de kamer onder het doel blijft; anders zoals bij `none` | Hetzelfde, per luchtwarmtepomp met kamerregeling; anders zoals bij `none` |

De preset aanvoeradvies verschijnt zodra je onder **Configureren → Experimenteel** een aanvoeradviessensor instelt. De preset comfort verschijnt zodra een warmtepomp kamerregeling aan heeft (zijn pagina onder **Configureren → Instellingen wijzigen**).

## Sensoren

Elke hub is een apparaat met deze entities:

| Entity | Beschrijving |
|--------|--------------|
| Climate | De virtuele thermostaat; de attributen bevatten de volledige systeemstatus (ruimte, ETA, status per warmtepomp, assist-timers, aanvoerregeling) |
| HPx modus | Per warmtepomp: de modus waarin PowerClimate hem laat draaien (`off`, `minimal`, `setpoint`, `boost`, `supply_advice`, `comfort`), met zijn status als attributen |
| Temperatuurverloop | Verandering van de ruimtetemperatuur (°C/u) |
| Waterverloop | Verandering van de aanvoerwatertemperatuur (°C/u) |
| Totaal vermogen | Som van de ingestelde vermogenssensoren |
| Doeltemperatuur | Het ruimtedoel van PowerClimate als sensor |
| Aanvoercorrectie | Setpointcorrectie van de aanvoertemperatuurregeling |
| HPx kamercorrectie | Per warmtepomp: setpointcorrectie van zijn kamerregeling (preset comfort) |

![De entities van een PowerClimate-hub.](docs/images/device-entities.png)

## Documentatie

- Detailed documentation (EN): [docs/README.md](docs/README.md)
- Gedetailleerde documentatie (NL): [docs/README-NL.md](docs/README-NL.md)
- Release notes: [CHANGELOG.md](CHANGELOG.md)

## Support

Issues en feature requests: gebruik de GitHub issue tracker die in de manifest van de integratie gelinkt is.
