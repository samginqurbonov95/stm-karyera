# O'zbekiston hududlari: viloyat -> (shaharlar, tumanlar)
REGIONS = [
    ("Qoraqalpog'iston Respublikasi", ["Nukus"],
     ["Amudaryo", "Beruniy", "Bo'zatov", "Chimboy", "Ellikqal'a", "Kegeyli", "Mo'ynoq", "Nukus", "Qanliko'l",
      "Qo'ng'irot", "Qorao'zak", "Shumanay", "Taxiatosh", "Taxtako'pir", "To'rtko'l", "Xo'jayli"]),
    ("Andijon viloyati", ["Andijon", "Xonobod"],
     ["Andijon", "Asaka", "Baliqchi", "Bo'ston", "Buloqboshi", "Izboskan", "Jalaquduq", "Marhamat", "Oltinko'l",
      "Paxtaobod", "Qo'rg'ontepa", "Shahrixon", "Ulug'nor", "Xo'jaobod"]),
    ("Buxoro viloyati", ["Buxoro", "Kogon"],
     ["Buxoro", "G'ijduvon", "Jondor", "Kogon", "Olot", "Peshku", "Qorako'l", "Qorovulbozor", "Romitan",
      "Shofirkon", "Vobkent"]),
    ("Farg'ona viloyati", ["Farg'ona", "Qo'qon", "Marg'ilon", "Quvasoy"],
     ["Bag'dod", "Beshariq", "Buvayda", "Dang'ara", "Farg'ona", "Furqat", "Oltiariq", "O'zbekiston", "Qo'shtepa",
      "Quva", "Rishton", "So'x", "Toshloq", "Uchko'prik", "Yozyovon"]),
    ("Jizzax viloyati", ["Jizzax"],
     ["Arnasoy", "Baxmal", "Do'stlik", "Forish", "G'allaorol", "Mirzacho'l", "Paxtakor", "Sharof Rashidov",
      "Yangiobod", "Zafarobod", "Zarbdor", "Zomin"]),
    ("Xorazm viloyati", ["Urganch", "Xiva"],
     ["Bog'ot", "Gurlan", "Hazorasp", "Qo'shko'pir", "Shovot", "Tuproqqal'a", "Urganch", "Xiva", "Xonqa",
      "Yangiariq", "Yangibozor"]),
    ("Namangan viloyati", ["Namangan"],
     ["Chortoq", "Chust", "Kosonsoy", "Mingbuloq", "Namangan", "Norin", "Pop", "To'raqo'rg'on", "Uchqo'rg'on",
      "Uychi", "Yangiqo'rg'on"]),
    ("Navoiy viloyati", ["Navoiy", "Zarafshon", "G'ozg'on"],
     ["Karmana", "Konimex", "Navbahor", "Nurota", "Qiziltepa", "Tomdi", "Uchquduq", "Xatirchi"]),
    ("Qashqadaryo viloyati", ["Qarshi", "Shahrisabz"],
     ["Chiroqchi", "Dehqonobod", "G'uzor", "Kasbi", "Kitob", "Koson", "Ko'kdala", "Mirishkor", "Muborak", "Nishon",
      "Qamashi", "Qarshi", "Shahrisabz", "Yakkabog'"]),
    ("Samarqand viloyati", ["Samarqand", "Kattaqo'rg'on"],
     ["Bulung'ur", "Ishtixon", "Jomboy", "Kattaqo'rg'on", "Narpay", "Nurobod", "Oqdaryo", "Pastdarg'om", "Paxtachi",
      "Payariq", "Qo'shrabot", "Samarqand", "Toyloq", "Urgut"]),
    ("Surxondaryo viloyati", ["Termiz"],
     ["Angor", "Bandixon", "Boysun", "Denov", "Jarqo'rg'on", "Muzrabot", "Oltinsoy", "Qiziriq", "Qumqo'rg'on",
      "Sariosiyo", "Sherobod", "Sho'rchi", "Termiz", "Uzun"]),
    ("Sirdaryo viloyati", ["Guliston", "Shirin", "Yangiyer"],
     ["Boyovut", "Guliston", "Mirzaobod", "Oqoltin", "Sardoba", "Sayxunobod", "Sirdaryo", "Xovos"]),
    ("Toshkent viloyati", ["Nurafshon", "Olmaliq", "Angren", "Bekobod", "Chirchiq", "Ohangaron", "Yangiyo'l"],
     ["Bekobod", "Bo'ka", "Bo'stonliq", "Chinoz", "O'rta Chirchiq", "Ohangaron", "Oqqo'rg'on", "Parkent", "Piskent",
      "Qibray", "Quyi Chirchiq", "Toshkent", "Yangiyo'l", "Yuqori Chirchiq", "Zangiota"]),
    ("Toshkent shahri", [],
     ["Bektemir", "Chilonzor", "Mirobod", "Mirzo Ulug'bek", "Olmazor", "Sergeli", "Shayxontohur", "Uchtepa",
      "Yakkasaroy", "Yangihayot", "Yashnobod", "Yunusobod"]),
]

FOREIGN = "Xorijiy davlat"


def build_places():
    groups = []
    for reg, cities, districts in REGIONS:
        items = [f"{reg}, {c} shahri" for c in cities]
        items += [f"{reg}, {d} tumani" for d in districts]
        groups.append((reg, items))
    groups.append(("Boshqa", [FOREIGN]))
    return groups


PLACE_GROUPS = build_places()
PLACES = {p for _, items in PLACE_GROUPS for p in items}
