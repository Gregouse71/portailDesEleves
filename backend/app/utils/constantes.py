"""
Constantes communes à toute l'application, identiques sur toutes les machines.
Ce qui dépend de la machine (base de données, clés secrètes...) va dans config.py.
"""

from zoneinfo import ZoneInfo

# Les dates sont stockées en UTC dans la base ; le site vit à l'heure de Paris
PARIS = ZoneInfo("Europe/Paris")
