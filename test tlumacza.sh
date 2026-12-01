export XDG_DATA_HOME="/media/internet/Ariva_dysk/argos/data"
/media/internet/Ariva_dysk/argos/venv/bin/python -c '
from argostranslate import translate
print("DE->PL:", translate.translate("Guten Morgen, wie geht es dir?", "de", "pl"))
print("FR->PL:", translate.translate("Bonjour, comment ça va ?", "fr", "pl"))
print("ES->PL:", translate.translate("Buenos días, ¿cómo estás?", "es", "pl"))
'
