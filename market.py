"""Shop allowlist. Never buy seals or click an unrecognised offer."""
import re
from strategy import names
WEIGHTS={'二进之冠':13,'双射之冠':16,'同盟':12,'苦修':13,'节俭':14,'加冕':13,'饱和集':10,'穷途之冠':12,
'公信之冠':15,'孤行之冠':15,'稳定结构':13,'好事之徒':13,'镜中之冠':10,'同乐之冠':10,'众者之冠':9,'流淌之冠':9,
'奇巧之冠':8,'白银生长':10,'群像':6,
'辐射':9,'同谋':10,'上流阶层':9,'孪生之冠':11,'双子之冠':8,'最后一战':10,
'安可':7,'亲与爱':9,'顺与从':8,'跳跃':7,'偶数至上':6,'奇数至上':6,'储君之冠':8,
'特权':9,'首秀':7,'默契之冠':8,'血亲之冠':7,'偶合之冠':7,'金月之冠':7,'霜雪之冠':7,'长风之冠':7,'血蔷之冠':7}
# 库拉蒂's classic shop. No additional item types or sale actions.
KURATI_WEIGHTS = {**WEIGHTS,
    '公信之冠': 0, '孤行之冠': 0, '稳定结构': 0, '好事之徒': 0,
    '镜中之冠': 0, '同乐之冠': 0, '众者之冠': 0, '流淌之冠': 0,
    '奇巧之冠': 0, '白银生长': 0, '群像': 0,
    '同盟': 0, '霜雪之冠': 0, '血蔷之冠': 0, '饱和集': 19, '亲与爱': 19,
    '血亲之冠': 13, '金月之冠': 12, '长风之冠': 12, '首秀': 11, '偶合之冠': 11,
    '特权': 14, '储君之冠': 12, '最后一战': 15, '苦修': 17, '节俭': 10,
    '双子之冠': 5, '默契之冠': 4, '顺与从': 3, '二进之冠': 8, '双射之冠': 11,
    '穷途之冠': 13, '加冕': 14, '同谋': 11, '孪生之冠': 12}
LAGER={'孤独拉格':('散证',10,2),'完美拉格':('族中秘闻',40,5),'四彩拉格':('四家族',40,4),
'琥珀拉格':('成对',15,2),'双料拉格':('双发',20,2),'同心拉格':('同族',15,3),
'五月拉格':('连环',30,3),'三花拉格':('三方',20,2),'烟熏拉格':('三二互证',25,3)}
REROLL_MIN=23  # reroll only with at least this much money
REROLL_TURNS=3  # and only in the first few shop passes
def should_reroll(st, money, turn, count_known=True, refreshed=False):
    """Allow one extra search late in a run with at least three slots empty."""
    if turn >= REROLL_TURNS:
        return False
    if money >= REROLL_MIN:
        return True
    slots = st.get('slots', 0)
    progress = re.fullmatch(r'([0-9]+)/([0-9]+)', st.get('cur_round') or '')
    if progress and count_known and not refreshed and turn == 0 and money >= 14 and slots > len(st['knowers']) and len(st['knowers']) < 3:
        rnd, total = map(int, progress.groups())
        if 3 <= rnd < total:
            return True
    if not st.get('offline_eval') or refreshed or not count_known or money < 15:
        return False
    if not progress or not slots or slots - len(st['knowers']) < 3:
        return False
    rnd, total = map(int, progress.groups())
    return 0 < rnd < total and total - rnd <= 3

def record_refresh(st):
    """Apply growth once, only after the shop charge is verified."""
    for k in st['knowers']:
        if k['name'] == '好事之徒':
            k['blue'] = k.get('blue', 0) + 20
            k['mult'] = round(k.get('mult', 1.0) + .1, 2)

def sale_status(card):
    """Per instance only. None means no positive evidence of a sale."""
    desc = re.sub(r'\s+', '', card.get('desc') or '')
    if card.get('fated') or re.search(
            r'宿命|(?:无|不|禁).{0,3}(?:卖出|出售)|(?:卖出|出售)或', desc):
        return False
    value = card.get('sellable')
    return value if type(value) is bool else None


def affordable(w,cost,money,rec,count=True):
    """Buy rule shared by pilot.shop and the simulator. cost 99 = price unread."""
    if cost>money or not 1<=cost<=18:return False
    if money-cost<5 and w<10:return False  # keep a small reserve except for strong cards
    return not (rec and not count)  # a knower only when the 知情者 x/y count is on screen
def offers(st,ls,*,weights=None):
    focused = weights is None and st.get('moon_feather') and st.get('focus_shop', False)
    if weights is None:
        weights = KURATI_WEIGHTS if focused else WEIGHTS
    held=names(st);slots=st.get('slots',6)-len(held);rnd=int((st.get('cur_round') or '1/1').split('/')[0])
    rows=[]
    for x,y in [(857,476),(1397,476),(857,698),(1397,698)]:
        title=[re.sub('[^一-鿿]','',l['t']) for l in ls if abs(l['cx']-(x-211))<=55 and abs(l['cy']-(y-167))<=12]
        if len(title)!=1:continue
        n=title[0]
        desc=''.join(l['t'].replace(' ','') for l in ls if x-294<l['cx']<x+80 and y-150<l['cy']<y-42)
        if n in LAGER:
            hand,blue,red=LAGER[n]
            if '提升' not in desc or hand not in desc:continue
            # A permanent upgrade consumes no knower slot. Prioritize actual usage.
            uses=st.get('played',{}).get(hand,0)
            w=8 if hand in ('散证','成对','双发') else 6
            w+=min(5,2*uses)
            if hand=='散证' and held & {'加冕','上流阶层','首秀'}:w+=2
            if hand=='成对' and '二进之冠' in held:w+=4
            if hand in ('成对','双发') and held&{'双射之冠','孪生之冠','双子之冠','默契之冠'}:w+=4
            if hand=='同族' and held&{'同盟','亲与爱','血亲之冠'}:w+=6
            if hand=='连环' and held&{'跳跃','顺与从'}:w+=5
            # 前期知情者不足 3 个时克制买低优先拉格，优先保留资金刷新/买入核心知情者
            if len(held)<3:w-=2
            rec=None
        elif n in weights and n not in held and slots>0 and not (st.get('no_face') and n in ('加冕','上流阶层','首秀','安可')):  # these need J/Q/K in the deck
            # 辐射使全部打出牌计分，与依赖未计分牌的知情者互斥
            if n in ('二进之冠','孤行之冠','稳定结构') and '辐射' in held:continue
            if n=='辐射' and held & {'二进之冠','孤行之冠','稳定结构'}:continue
            if n=='群像' and not (held & {'上流阶层','首秀','安可'}):continue
            w=weights[n]
            rec=dict(id={'穷途之冠':'qiongtu','同盟':'alliance','辐射':'radiate','苦修':'kuxiu'}.get(n,'named'),name=n)
            if n=='好事之徒':rec['blue']=20;rec['mult']=1.0
            if re.search('恐惧[：:]',desc):rec['blue']=rec.get('blue',0)+50;w+=5
            if re.search('狡猾[：:]',desc):rec['red']=10;w+=3
            if re.search('[愉怵]悦[：:]',desc):rec['joy']=1.5;w+=6
            if '加冕' in held and n=='安可':w+=9
            if n=='苦修' and rnd>8:w-=6
            if n=='好事之徒' and rnd>9:w-=5
            if n=='白银生长' and rnd>6:w-=5
            if n=='群像':w+=8
            if n=='奇巧之冠' and '奇数至上' in held:w+=4
            # 03 劳伦（无 J/Q/K）全牌库均为奇偶数，提升奇偶类知情者权重
            if st.get('no_face') and n in ('偶合之冠','偶数至上','奇数至上','奇巧之冠'):w+=3
            if n=='同乐之冠' and '同盟' in held:w+=3
            if n=='流淌之冠' and '跳跃' in held:w+=3
            if n=='安可' and '上流阶层' in held:w+=5
            if n=='亲与爱' and '同盟' in held:w+=5
            if n in ('特权','跳跃','首秀','同盟','金月之冠','长风之冠','血蔷之冠','霜雪之冠','偶合之冠') and '双射之冠' in held:w-=3
            # 中后期仍无乘算型知情者时，放行最后一战兜底，避免被留槽保护跳过
            if n=='最后一战' and rnd>=7 and not (held & {'苦修','加冕','亲与爱','顺与从','最后一战','好事之徒'}):w+=2
            if slots<=2 and w<11:w-=4
            if '宿命' in desc and w<10:w-=3
        else:continue
        if focused:
            if rec and w < 11:
                continue
            if not rec:
                if hand == '同族':
                    w = 20
                elif uses < 2:
                    continue
        if w>=8:rows.append((w,n,x,y,rec))
    return sorted(rows,key=lambda item:-item[0])



def select_lagers(st, rows):
    """Prefer upgrades to the two most frequently played hand types."""
    played = st.get('played', {})
    top = sorted(played, key=played.get, reverse=True)[:2]
    main = {name for name in top if played[name] >= 2}
    if len(main) < 2:
        main.update(('成对', '双发'))
    return [row for row in rows if row[1] not in LAGER or LAGER[row[1]][0] in main]
