"""云区域代码 → (城市, ISO2, 纬度, 经度)。来源：各云厂商官网公开的区域列表（城市级，坐标为城市近似中心，非机房坐标）。2026-12 整理。"""
R = {}
def add(provider, rows):
    for line in rows.strip().splitlines():
        code, city, cc, lat, lon = [x.strip() for x in line.split("|")]
        R[(provider, code)] = (city, cc, float(lat), float(lon))

add("Amazon", """
us-east-1|Ashburn (N. Virginia)|US|39.04|-77.49
us-east-2|Columbus (Ohio)|US|39.96|-83.00
us-west-1|San Jose (N. California)|US|37.34|-121.89
us-west-2|Boardman (Oregon)|US|45.84|-119.70
af-south-1|Cape Town|ZA|-33.92|18.42
ap-east-1|Hong Kong|HK|22.32|114.17
ap-east-2|Taipei|TW|25.03|121.56
ap-south-1|Mumbai|IN|19.08|72.88
ap-south-2|Hyderabad|IN|17.39|78.49
ap-southeast-1|Singapore|SG|1.35|103.82
ap-southeast-2|Sydney|AU|-33.87|151.21
ap-southeast-3|Jakarta|ID|-6.21|106.85
ap-southeast-4|Melbourne|AU|-37.81|144.96
ap-southeast-5|Kuala Lumpur|MY|3.14|101.69
ap-southeast-6|Auckland|NZ|-36.85|174.76
ap-southeast-7|Bangkok|TH|13.76|100.50
ap-northeast-1|Tokyo|JP|35.68|139.69
ap-northeast-2|Seoul|KR|37.57|126.98
ap-northeast-3|Osaka|JP|34.69|135.50
ca-central-1|Montreal|CA|45.50|-73.57
ca-west-1|Calgary|CA|51.05|-114.07
eu-central-1|Frankfurt|DE|50.11|8.68
eu-central-2|Zurich|CH|47.38|8.54
eu-west-1|Dublin|IE|53.35|-6.26
eu-west-2|London|GB|51.51|-0.13
eu-west-3|Paris|FR|48.86|2.35
eu-south-1|Milan|IT|45.46|9.19
eu-south-2|Zaragoza (Aragon)|ES|41.65|-0.89
eu-north-1|Stockholm|SE|59.33|18.07
il-central-1|Tel Aviv|IL|32.09|34.78
me-south-1|Manama|BH|26.23|50.59
me-central-1|Abu Dhabi/Dubai|AE|24.45|54.38
mx-central-1|Queretaro|MX|20.59|-100.39
sa-east-1|Sao Paulo|BR|-23.55|-46.63
us-gov-west-1|Oregon (GovCloud)|US|45.52|-122.68
us-gov-east-1|Columbus (GovCloud)|US|39.96|-83.00
cn-north-1|Beijing|CN|39.90|116.40
cn-northwest-1|Ningxia (Zhongwei)|CN|37.51|105.19
""")
add("Google", """
us-east1|Moncks Corner (S. Carolina)|US|33.20|-80.01
us-east4|Ashburn (N. Virginia)|US|39.04|-77.49
us-east5|Columbus (Ohio)|US|39.96|-83.00
us-central1|Council Bluffs (Iowa)|US|41.26|-95.86
us-south1|Dallas|US|32.78|-96.80
us-west1|The Dalles (Oregon)|US|45.60|-121.18
us-west2|Los Angeles|US|34.05|-118.24
us-west3|Salt Lake City|US|40.76|-111.89
us-west4|Las Vegas|US|36.17|-115.14
northamerica-northeast1|Montreal|CA|45.50|-73.57
northamerica-northeast2|Toronto|CA|43.65|-79.38
northamerica-south1|Queretaro|MX|20.59|-100.39
southamerica-east1|Sao Paulo|BR|-23.55|-46.63
southamerica-west1|Santiago|CL|-33.45|-70.67
europe-west1|St. Ghislain|BE|50.47|3.82
europe-west2|London|GB|51.51|-0.13
europe-west3|Frankfurt|DE|50.11|8.68
europe-west4|Eemshaven|NL|53.44|6.83
europe-west6|Zurich|CH|47.38|8.54
europe-west8|Milan|IT|45.46|9.19
europe-west9|Paris|FR|48.86|2.35
europe-west10|Berlin|DE|52.52|13.40
europe-west12|Turin|IT|45.07|7.69
europe-southwest1|Madrid|ES|40.42|-3.70
europe-north1|Hamina|FI|60.57|27.20
europe-north2|Stockholm|SE|59.33|18.07
europe-central2|Warsaw|PL|52.23|21.01
me-central1|Doha|QA|25.29|51.53
me-central2|Dammam|SA|26.43|50.10
me-west1|Tel Aviv|IL|32.09|34.78
africa-south1|Johannesburg|ZA|-26.20|28.05
asia-east1|Changhua County|TW|24.08|120.54
asia-east2|Hong Kong|HK|22.32|114.17
asia-northeast1|Tokyo|JP|35.68|139.69
asia-northeast2|Osaka|JP|34.69|135.50
asia-northeast3|Seoul|KR|37.57|126.98
asia-south1|Mumbai|IN|19.08|72.88
asia-south2|Delhi|IN|28.61|77.21
asia-southeast1|Jurong West|SG|1.34|103.71
asia-southeast2|Jakarta|ID|-6.21|106.85
asia-southeast3|Bangkok|TH|13.76|100.50
australia-southeast1|Sydney|AU|-33.87|151.21
australia-southeast2|Melbourne|AU|-37.81|144.96
""")
add("Microsoft", """
eastus|Virginia|US|37.37|-79.82
eastus2|Virginia|US|36.67|-78.39
centralus|Iowa|US|41.59|-93.60
northcentralus|Illinois|US|41.88|-87.63
southcentralus|Texas|US|29.42|-98.49
westcentralus|Wyoming|US|41.14|-104.82
westus|California|US|37.78|-122.42
westus2|Washington|US|47.23|-119.85
westus3|Phoenix|US|33.45|-112.07
canadacentral|Toronto|CA|43.65|-79.38
canadaeast|Quebec City|CA|46.81|-71.21
brazilsouth|Sao Paulo State|BR|-23.55|-46.63
brazilsoutheast|Rio|BR|-22.91|-43.17
mexicocentral|Queretaro|MX|20.59|-100.39
chilecentral|Santiago|CL|-33.45|-70.67
northeurope|Dublin|IE|53.35|-6.26
westeurope|Amsterdam|NL|52.37|4.90
uksouth|London|GB|51.51|-0.13
ukwest|Cardiff|GB|51.48|-3.18
francecentral|Paris|FR|48.86|2.35
francesouth|Marseille|FR|43.30|5.37
germanywestcentral|Frankfurt|DE|50.11|8.68
germanynorth|Berlin|DE|52.52|13.40
switzerlandnorth|Zurich|CH|47.38|8.54
switzerlandwest|Geneva|CH|46.20|6.14
norwayeast|Oslo|NO|59.91|10.75
norwaywest|Stavanger|NO|58.97|5.73
swedencentral|Gavle|SE|60.67|17.14
polandcentral|Warsaw|PL|52.23|21.01
italynorth|Milan|IT|45.46|9.19
spaincentral|Madrid|ES|40.42|-3.70
austriaeast|Vienna|AT|48.21|16.37
belgiumcentral|Brussels|BE|50.85|4.35
israelcentral|Israel|IL|32.09|34.78
qatarcentral|Doha|QA|25.29|51.53
uaenorth|Dubai|AE|25.20|55.27
uaecentral|Abu Dhabi|AE|24.45|54.38
southafricanorth|Johannesburg|ZA|-26.20|28.05
southafricawest|Cape Town|ZA|-33.92|18.42
eastasia|Hong Kong|HK|22.32|114.17
southeastasia|Singapore|SG|1.35|103.82
japaneast|Tokyo|JP|35.68|139.69
japanwest|Osaka|JP|34.69|135.50
koreacentral|Seoul|KR|37.57|126.98
koreasouth|Busan|KR|35.18|129.08
centralindia|Pune|IN|18.52|73.86
southindia|Chennai|IN|13.08|80.27
westindia|Mumbai|IN|19.08|72.88
indonesiacentral|Jakarta|ID|-6.21|106.85
malaysiawest|Kuala Lumpur|MY|3.14|101.69
newzealandnorth|Auckland|NZ|-36.85|174.76
australiaeast|Sydney|AU|-33.87|151.21
australiasoutheast|Melbourne|AU|-37.81|144.96
australiacentral|Canberra|AU|-35.28|149.13
australiacentral2|Canberra|AU|-35.28|149.13
""")
add("Oracle", """
us-ashburn-1|Ashburn|US|39.04|-77.49
us-phoenix-1|Phoenix|US|33.45|-112.07
us-sanjose-1|San Jose|US|37.34|-121.89
us-chicago-1|Chicago|US|41.88|-87.63
ca-toronto-1|Toronto|CA|43.65|-79.38
ca-montreal-1|Montreal|CA|45.50|-73.57
sa-saopaulo-1|Sao Paulo|BR|-23.55|-46.63
sa-vinhedo-1|Vinhedo|BR|-23.03|-46.98
sa-santiago-1|Santiago|CL|-33.45|-70.67
sa-valparaiso-1|Valparaiso|CL|-33.05|-71.62
sa-bogota-1|Bogota|CO|4.71|-74.07
mx-queretaro-1|Queretaro|MX|20.59|-100.39
mx-monterrey-1|Monterrey|MX|25.69|-100.32
uk-london-1|London|GB|51.51|-0.13
uk-cardiff-1|Newport|GB|51.58|-3.00
eu-frankfurt-1|Frankfurt|DE|50.11|8.68
eu-amsterdam-1|Amsterdam|NL|52.37|4.90
eu-zurich-1|Zurich|CH|47.38|8.54
eu-paris-1|Paris|FR|48.86|2.35
eu-marseille-1|Marseille|FR|43.30|5.37
eu-milan-1|Milan|IT|45.46|9.19
eu-madrid-1|Madrid|ES|40.42|-3.70
eu-stockholm-1|Stockholm|SE|59.33|18.07
eu-jovanovac-1|Jovanovac|RS|44.06|20.83
me-jeddah-1|Jeddah|SA|21.49|39.19
me-riyadh-1|Riyadh|SA|24.71|46.68
me-dubai-1|Dubai|AE|25.20|55.27
me-abudhabi-1|Abu Dhabi|AE|24.45|54.38
il-jerusalem-1|Jerusalem|IL|31.77|35.21
af-johannesburg-1|Johannesburg|ZA|-26.20|28.05
ap-tokyo-1|Tokyo|JP|35.68|139.69
ap-osaka-1|Osaka|JP|34.69|135.50
ap-seoul-1|Seoul|KR|37.57|126.98
ap-chuncheon-1|Chuncheon|KR|37.88|127.73
ap-mumbai-1|Mumbai|IN|19.08|72.88
ap-hyderabad-1|Hyderabad|IN|17.39|78.49
ap-singapore-1|Singapore|SG|1.35|103.82
ap-singapore-2|Singapore|SG|1.35|103.82
ap-sydney-1|Sydney|AU|-33.87|151.21
ap-melbourne-1|Melbourne|AU|-37.81|144.96
ap-batam-1|Batam|ID|1.05|104.03
""")
