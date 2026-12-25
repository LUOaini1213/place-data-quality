"""名字和地址的规整、相似度。官方站牌爱用缩写，先展开再比。"""
import difflib
import functools
import re

SHORT = dict(p.split("=") for p in """
opp=opposite bef=before aft=after btw=between nr=near stn=station int=interchange ter=terminal rd=road
ave=avenue av=avenue dr=drive cres=crescent cl=close jln=jalan lor=lorong bt=bukit upp=upper up=upper lwr=lower nth=north
sth=south ctrl=central ctr=centre cntr=centre center=centre pk=park cplx=complex condo=condominium ind=industrial
est=estate sch=school pr=primary pri=primary sec=secondary hq=headquarters tg=tanjong kg=kampong pt=point
hosp=hospital lib=library mkt=market gdn=garden gdns=gardens gr=grove lk=link pl=place ln=lane wk=walk
hts=heights ht=height vw=view vil=village vill=village tp=temple ch=church bldg=building blk=block blks=block
blocks=block shop=shopping hse=house govt=government polytech=polytechnic univ=university inst=institute
instn=institution intl=international natl=national nat'l=national int'l=international tech=technology tpt=transport
trspt=transport s'pore=singapore w'lands=woodlands c'wealth=commonwealth m'sia=malaysia s'goon=serangoon a'space=aerospace
sg=sungei ftry=factory whse=warehouse svc=service svcs=services ctrs=centre mt=mount terr=terrace ter.=terminal
pav=pavilion mjd=masjid masj=masjid cemy=cemetery cem=cemetery ent=entrance bus=bus dept=department
rsvr=reservoir resvr=reservoir res=reservoir checkpt=checkpoint stad=stadium cath=cathedral kindergtn=kindergarten
apts=apartments apt=apartments chk=chinese &=and saint=st
bet=between btwn=between blks=block mque=mosque ltd=limited pte=private ct=court twrs=towers twr=tower coll=college
engrg=engineering env=environment reh=rehabilitation meth=methodist sq=square mfg=manufacturing g=gate hme=home acad=academy wtr=water
swim=swimming adm=admin presby=presbyterian chr=christian assn=association corp=corporation snr=senior jnr=junior
jr=junior div=division pde=parade fty=factory med=medical distripk=distripark off=office insp=inspection rehab=rehabilitation
warehse=warehouse clubhse=clubhouse townhse=townhouse veh=vehicle v=village blvd=boulevard trg=training plt=plant
reclam=reclamation n'hood=neighbourhood r'ford=rutherford sci=science child=children min=ministry assocs=associates
bros=brothers biz=business wks=works log=logistics metals=metal halls=hall resorts=resort kampung=kampong
""".split())
# 一个缩写对应几个词的：整词替换
PHRASE = {"po": "post office", "fc": "food centre", "jc": "junior college", "lp": "lamp post", "cck": "choa chu kang",
          "amk": "ang mo kio", "tpy": "toa payoh", "pie": "pan island expressway", "cte": "central expressway",
          "aye": "ayer rajah expressway", "tpe": "tampines expressway", "sle": "seletar expressway",
          "bke": "bukit timah expressway", "kje": "kranji expressway", "kpe": "kallang paya lebar expressway",
          "nus": "national university singapore", "nuh": "national university hospital",
          "ntu": "nanyang technological university", "smu": "singapore management university",
          "sutd": "singapore university technology design", "sit": "singapore institute technology",
          "kk": "kandang kerbau", "poly": "polytechnic", "cc": "community club", "cp": "carpark"}
FOOD_NOISE = set("and at the of".split())


@functools.lru_cache(maxsize=None)
def tokens(name):
    s = (name or "").lower().replace("’", "'").replace(" st ", " street ")
    s = re.sub(r"\bst\.?$", "street", s)
    s = re.sub(r"\bctr\b", "centre", s)
    s = s.replace("@", " @ ").replace("car park", "carpark").replace("p/g", "playground").replace("/", " / ").replace("(", " ").replace(")", " ")
    out = []
    for t in re.findall(r"[a-z0-9'&@.]+|/|[^\x00-\x7f]+", s):
        if t == "/":
            continue
        t = t.strip(".").replace(".", "")
        t = SHORT.get(t, t).replace("'", "")
        for w in PHRASE.get(t, t).split():
            if w and w not in FOOD_NOISE and w != "@":
                out.append(w)
    return tuple(out)


def clean(name):
    return " ".join(tokens(name))


@functools.lru_cache(maxsize=None)
def similarity(a, b):
    """0 到 1：把词排好序后的字符重合度。一边没有名字就是 0。"""
    x, y = sorted(tokens(a)), sorted(tokens(b))
    if not x or not y:
        return 0.0
    chars = difflib.SequenceMatcher(None, " ".join(x), " ".join(y), autojunk=False).ratio()
    common = len(set(x) & set(y))
    return max(chars, common / len(set(x) | set(y)))


def best_similarity(official, *others):
    """官方小贩中心名字里常有别名，写成「地址 (别名) / 楼名」，拆开后取最像的一段。"""
    parts = [p for p in re.split(r"[/()]", official) if len(p.strip()) > 3] + [official]
    return max((similarity(p, o) for p in parts for o in others if o), default=0.0)


def house(s):
    m = re.search(r"\d+[a-z]?", (s or "").lower())
    return m.group(0) if m else ""


@functools.lru_cache(maxsize=None)
def exit_name(name):
    """从地铁出口名字里去掉线路代号、出口号和「站」字，只留站名。"""
    s = re.sub(r"\([^)]*\)", " ", name or "")
    s = re.sub(r"\b(exit|entrance)\b.*$", " ", s, flags=re.I)
    s = re.sub(r"\b(mrt|lrt|station|stn)\b", " ", s, flags=re.I)
    return re.sub(r"[\s\-,]+", " ", s).strip()


DIRECTION = {"opposite", "before", "after", "between"}


def one_typo(a, b):
    """只有一个词不同，而且这个词不含数字、只差一两个字母。"""
    x, y = tokens(a), tokens(b)
    if len(x) != len(y):
        return False
    diff = [(p, q) for p, q in zip(x, y) if p != q]
    if len(diff) != 1:
        return False
    p, q = diff[0]
    if re.search(r"\d", p + q) or min(len(p), len(q)) < 5 or p in DIRECTION or q in DIRECTION:
        return False
    return difflib.SequenceMatcher(None, p, q, autojunk=False).ratio() >= 0.8


def compare_names(official, mapped, low=0.5):
    """两个站名是不是一回事。返回 same、different 或 unsure，外加理由。"""
    if not official or not mapped:
        return "unsure", "有一边没有名字"
    x, y = set(tokens(official)), set(tokens(mapped))
    if x == y:
        return "same", "展开缩写后一样"
    if one_typo(official, mapped):
        return "same", "只差一两个字母，按拼写问题算"
    if (x & DIRECTION) != (y & DIRECTION) and (x & DIRECTION) and (y & DIRECTION):
        return "different", "方位词不同"
    nx, ny = ({t for t in s if re.search(r"\d", t)} for s in (x, y))
    if nx and ny and not nx & ny:
        return "different", "号码不同"
    if similarity(official, mapped) < low:
        return "different", "名字差得远"
    return "unsure", "规则拿不准"
