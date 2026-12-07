"""行业映射：ISIC Rev.4 → OECD ICIO（2023 版 45 部门）代码；名称/行业标签关键词 → ISIC。
规则为人工整理（2026-12），每条结果都返回依据，供 service_relations.py 使用。"""
import re

ICIO_LABEL = {
 "A01_02": "农林业", "A03": "渔业", "B05_06": "煤炭、油气开采", "B07_08": "金属及其他矿采选", "B09": "采矿辅助服务",
 "C10T12": "食品饮料烟草", "C13T15": "纺织服装皮革", "C16": "木材制品", "C17_18": "造纸印刷", "C19": "石油焦炭",
 "C20": "化学品", "C21": "医药", "C22": "橡胶塑料", "C23": "非金属矿物制品", "C24": "基本金属", "C25": "金属制品",
 "C26": "计算机、电子和光学产品", "C27": "电气设备", "C28": "机械设备", "C29": "汽车", "C30": "其他运输设备",
 "C31T33": "其他制造及修理", "D": "电力燃气", "E": "供水与废物处理", "F": "建筑", "G": "批发零售",
 "H49": "陆路运输", "H50": "水上运输", "H51": "航空运输", "H52": "仓储与运输辅助", "H53": "邮政快递",
 "I": "住宿餐饮", "J58T60": "出版、影视、广播", "J61": "电信", "J62_63": "IT 与信息服务", "K": "金融保险",
 "L": "房地产", "M": "专业、科学和技术服务", "N": "行政和支持服务", "O": "公共管理与国防", "P": "教育",
 "Q": "卫生和社会工作", "R": "文体娱乐", "S": "其他服务", "T": "家庭雇佣"}

def isic_to_icio(isic):
    """isic: 如 'J62'、'6201'、'K'、'64'。返回 (icio, isic_division) 或 (None, None)。"""
    s = (isic or "").strip().upper()
    m = re.match(r"^([A-U])?(\d{2})", s)
    if not m:
        return ({"A": "A01_02", "B": "B05_06", "D": "D", "E": "E", "F": "F", "G": "G", "I": "I", "K": "K", "L": "L",
                 "M": "M", "N": "N", "O": "O", "P": "P", "Q": "Q", "R": "R", "S": "S", "T": "T"}.get(s[:1]), s[:1] or None) if s else (None, None)
    d = int(m.group(2))
    tbl = [((1, 2), "A01_02"), ((3, 3), "A03"), ((5, 6), "B05_06"), ((7, 8), "B07_08"), ((9, 9), "B09"),
           ((10, 12), "C10T12"), ((13, 15), "C13T15"), ((16, 16), "C16"), ((17, 18), "C17_18"), ((19, 19), "C19"),
           ((20, 20), "C20"), ((21, 21), "C21"), ((22, 22), "C22"), ((23, 23), "C23"), ((24, 24), "C24"), ((25, 25), "C25"),
           ((26, 26), "C26"), ((27, 27), "C27"), ((28, 28), "C28"), ((29, 29), "C29"), ((30, 30), "C30"), ((31, 33), "C31T33"),
           ((35, 35), "D"), ((36, 39), "E"), ((41, 43), "F"), ((45, 47), "G"), ((49, 49), "H49"), ((50, 50), "H50"),
           ((51, 51), "H51"), ((52, 52), "H52"), ((53, 53), "H53"), ((55, 56), "I"), ((58, 60), "J58T60"), ((61, 61), "J61"),
           ((62, 63), "J62_63"), ((64, 66), "K"), ((68, 68), "L"), ((69, 75), "M"), ((77, 82), "N"), ((84, 84), "O"),
           ((85, 85), "P"), ((86, 88), "Q"), ((90, 93), "R"), ((94, 96), "S"), ((97, 98), "T")]
    for (a, b), c in tbl:
        if a <= d <= b:
            sec = "ABBBBCCCCCCCCCCCCCCCCCCCCCCCDEEEEFFFGGGHHHHHIIJJJJJJKKKLMMMMMMMNNNNNNOPQQQRRRRSSSTT"
            return c, "%02d" % d
    return None, None

# 关键词规则：(正则, ISIC 门类/大类, 说明)。按顺序匹配，先具体后宽泛。
KW = [
 (r"\b(ministry|ministerio|government|gouvernement|federal|municipal|city of|county of|state of|council|department of|agency|police|army|defen[cs]e|parliament|bundes|regierung)\b|政府|人民", "O84", "名称含政府/机关"),
 (r"\b(bank|banco|banque|bancorp|bancshares|sparkasse|volksbank|raiffeisen|credit union|savings|kreditbank)\b|銀行|银行", "K64", "名称含银行"),
 (r"\b(insurance|assurance|insurer|reinsurance|versicherung|seguros|life insurance)\b|保险|保險", "K65", "名称含保险"),
 (r"\b(stock exchange|securities|capital markets|asset management|investment|financial|finance|fintech|payments?|visa|mastercard|paypal|broker|trading|clearing|bourse|nasdaq|nyse|cme group|deutsche b[oö]rse|euronext|lseg)\b|证券|證券|金融", "K66", "名称含金融/证券/支付"),
 (r"\b(university|universit[aéäy]|universidad|universidade|college|school|academy|hochschule|polytechnic|institute of technology|education|research and education|ren\b|nren|edu)\b|大学|大學|学院", "P85", "名称含大学/学院/教育科研网"),
 (r"\b(hospital|health|healthcare|clinic|medical|klinik|nhs)\b|医院|醫院", "Q86", "名称含医院/医疗"),
 (r"\b(pharma|pharmaceutical|biotech|therapeutics|bayer|novartis|pfizer|roche|sanofi|astrazeneca|gsk)\b|制药|製藥", "C21", "名称含制药"),
 (r"\b(energy|electric|electricity|power|utility|utilities|grid|stadtwerke|energie|gas & electric|edf|enel|iberdrola|e\.on)\b|电力|電力|能源", "D35", "名称含电力/能源/公用事业"),
 (r"\b(oil|petroleum|petro|refin\w*|shell|exxon|chevron|aramco)\b|石油|石化", "B06", "名称含石油"),
 (r"\b(airlines?|airways|aviation|airport|lufthansa|emirates)\b|航空", "H51", "名称含航空"),
 (r"\b(railway|rail|bahn|metro|transit|transport|logistics|shipping|maersk|freight|post|postal|courier|dhl|fedex|ups)\b|铁路|物流|邮政", "H52", "名称含运输/物流/邮政"),
 (r"\b(automotive|motors?|volkswagen|toyota|bmw|daimler|mercedes|tesla|ford|honda|nissan|hyundai|renault|stellantis)\b|汽车", "C29", "名称含汽车"),
 (r"\b(semiconductor|electronics|intel|nvidia|amd|samsung electronics|sony|apple|cisco|juniper|nokia|ericsson|huawei technologies|lenovo|dell|hp inc|hewlett)\b|电子|半导体", "C26", "名称含电子/半导体/设备厂商"),
 (r"\b(retail|store|shop|mart|supermarket|e-?commerce|walmart|ebay|alibaba|jd\.com|rakuten|zalando|ikea)\b|零售|商城", "G47", "名称含零售/电商"),
 (r"\b(hotel|hospitality|booking|airbnb|expedia|restaurant)\b|酒店", "I55", "名称含酒店/住宿"),
 (r"\b(game|games|gaming|esports|riot|blizzard|valve|epic games|steam|ubisoft|nintendo|playstation|roblox)\b|游戏", "J58", "名称含游戏"),
 (r"\b(media|tv|television|broadcast\w*|radio|news|film|studio|entertainment|music|streaming|netflix|spotify|bbc|disney|video)\b|传媒|电视|广播", "J60", "名称含媒体/广播/视频"),
 (r"\b(publishing|publisher|press|newspaper|zeitung)\b|出版|报业", "J58", "名称含出版"),
 (r"\b(consulting|accounting|law|legal|engineering|architects?|research(?! and education))\b|咨询|律师", "M70", "名称含咨询/专业服务"),
 (r"\b(real estate|property|properties|reit|realty)\b|地产", "L68", "名称含地产"),
 (r"\b(construction|builders?)\b|建筑|建设", "F42", "名称含建筑"),
 (r"\b(foundation|association|society|church|non-?profit|ngo|org\b)\b|协会|基金会", "S94", "名称含协会/非营利"),
 (r"\b(cloud|hosting|host|server|servers|datacenter|data cent(er|re)|colo\w*|vps|cdn|dns|software|saas|it services|systems|technologies|tech|digital|web|internet|labs?|security|cyber)\b|云|数据|科技|软件|信息", "J63", "名称含云/托管/软件/IT"),
 (r"\b(telecom\w*|telekom|telefonica|telefónica|telco|mobile|wireless|cellular|broadband|fib(er|re)|cable|carrier|transit|backbone|isp|internet service|communications?|networks?|net\b|tele\w*)\b|电信|電信|移动|联通|通信|網路|网络", "J61", "名称含电信/宽带/网络"),
]
KWC = [(re.compile(p, re.I), i, n) for p, i, n in KW]

def classify_text(text):
    """返回 (isic, 依据) 或 (None, None)。"""
    t = text or ""
    for rx, isic, note in KWC:
        if rx.search(t):
            return isic, note
    return None, None

# PeeringDB info_type → (ISIC, 说明, 是否仅作缺省)
PDB_TYPE = {
 "NSP": ("J61", "PeeringDB info_type=NSP（网络服务商/传输）", False),
 "Cable/DSL/ISP": ("J61", "PeeringDB info_type=接入 ISP", False),
 "Content": ("J63", "PeeringDB info_type=Content（内容/云/托管），缺省归 IT 与信息服务", True),
 "Enterprise": (None, "PeeringDB info_type=Enterprise（行业需按名称/Wikidata 判断）", True),
 "Educational/Research": ("P85", "PeeringDB info_type=教育科研", False),
 "Non-Profit": ("S94", "PeeringDB info_type=非营利", True),
 "Government": ("O84", "PeeringDB info_type=政府", False),
 "Route Server": ("J61", "PeeringDB info_type=路由服务器（互联基础设施）", False),
 "Route Collector": ("J61", "PeeringDB info_type=路由收集器（互联基础设施）", False),
 "Network Services": ("J63", "PeeringDB info_type=网络服务（DNS/安全等）", True),
}

# Wikidata 行业（P452）英文标签 → ISIC（先具体后宽泛）
IND = [
 (r"agricultur|farming|forestry|plantation|livestock|crop", "A01"), (r"fishing|fisher|aquacult", "A03"),
 (r"coal|petroleum|oil and gas|natural gas|oil industry|oil exploration|upstream", "B06"), (r"mining|metal ore|gold|iron ore|copper|quarr", "B07"),
 (r"food|beverage|brewing|brewery|beer|wine|dairy|meat|tobacco|confection|bakery|soft drink|distill", "C10"),
 (r"textile|clothing|apparel|fashion|footwear|leather|garment", "C14"), (r"wood|lumber|timber|furniture", "C16"),
 (r"paper|pulp|printing", "C17"), (r"refin|petrochemical", "C19"), (r"chemical|fertili[sz]er|cosmetic|personal care|paint|plastics", "C20"),
 (r"pharma|biotech|drug|medicine|life science|vaccine", "C21"), (r"rubber|tire|tyre", "C22"),
 (r"cement|glass|ceramic|building material", "C23"), (r"steel|alumin|metallurg|non-ferrous|basic metal", "C24"),
 (r"semiconductor|electronic|computer hardware|consumer electronics|optic|telecommunications equipment|electronics", "C26"),
 (r"electrical equipment|battery|batteries|appliance", "C27"), (r"machine|industrial equipment|engineering industry", "C28"),
 (r"automotive|automobile|motor vehicle|car manufactur|auto parts", "C29"),
 (r"aerospace|aircraft|shipbuilding|railway vehicle|defen[cs]e industry|arms industry", "C30"),
 (r"electric utility|electricity|electric power|energy industry|renewable energy|power generation|utility|natural gas distribution|energy", "D35"),
 (r"water|waste|recycling|sewage", "E36"), (r"construction|civil engineering|homebuilding", "F41"),
 (r"retail|supermarket|e-commerce|online shopping|wholesale|department store|trade|distribution|dealership", "G47"),
 (r"airline|aviation|airport", "H51"), (r"shipping|maritime|container", "H50"), (r"rail|trucking|road transport|public transport|bus", "H49"),
 (r"logistics|freight|warehous", "H52"), (r"postal|courier|parcel", "H53"),
 (r"hotel|hospitality|restaurant|food service|tourism|travel", "I55"),
 (r"video game|publishing|newspaper|magazine|book", "J58"), (r"film|television|broadcast|mass media|media|entertainment industry|music industry|streaming|radio", "J60"),
 (r"telecommunication|mobile phone|internet service provider|telecom|wireless|cable television", "J61"),
 (r"software|information technology|internet|cloud computing|data|web|it service|computer programming|cybersecurity|artificial intelligence|search engine|social media", "J62"),
 (r"bank|financial|finance|investment|insurance|asset management|private equity|venture capital|payment|stock exchange|fintech|reinsurance|credit|brokerage", "K64"),
 (r"real estate|property", "L68"),
 (r"consult|accounting|legal|law firm|advertising|marketing|architecture|engineering service|research|market research", "M70"),
 (r"staffing|employment|security service|facility management|rental|leasing|outsourc|business service", "N78"),
 (r"government|public administration|defen[cs]e|military", "O84"), (r"education|university|school|training", "P85"),
 (r"health|hospital|medical|clinic|nursing", "Q86"), (r"sport|gambling|casino|leisure|amusement|arts|museum", "R93"),
 (r"conglomerate|holding", None),
]
INDC = [(re.compile(p, re.I), i) for p, i in IND]

def classify_industry(label):
    for rx, isic in INDC:
        if rx.search(label or ""):
            return isic
    return None
