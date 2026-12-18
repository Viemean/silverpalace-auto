"""Foreground-only red vine driver. No reward, refill, seal or endless actions."""
import os,sys,time,re,json,ctypes
from pathlib import Path
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
import game,look,advise,capture,recog
from act import act
from PIL import Image
LAST='';CLICKS=0
def log(*a):
    global LAST
    msg=time.strftime('%H:%M:%S ')+' '.join(map(str,a))
    from privacy import scrub
    msg=scrub(msg)
    LAST=msg[9:]
    try:print(msg,flush=True)
    except (UnicodeError,OSError,ValueError):pass  # console code page (e.g. cp950) may lack a character
    with (root/'auto.log').open('a',encoding='utf8') as f:print(msg,file=f)
def save(st):
    tmp=root/'next.json'
    tmp.write_text(json.dumps(st,ensure_ascii=False,indent=1),encoding='utf8')
    tmp.replace(root/'state.json')
IS_LINUX = sys.platform.startswith("linux")
def check():
    if (root/"card.stop").exists():raise SystemExit('F8')
    if IS_LINUX:
        b=capture.client_rect(1)
        if (b['width'],b['height'])!=(1920,1080):raise SystemExit('游戏最小化或尺寸变化')
        return
    u=ctypes.windll.user32
    if u.GetAsyncKeyState(119)&0x8001:raise SystemExit('F8')
    h=capture.find_window();b=capture.client_rect(h)
    if u.IsIconic(h) or (b['width'],b['height'])!=(1920,1080):raise SystemExit('游戏最小化或尺寸变化')  # background mode: game may be covered
def click(x,y,delay=.7):
    global CLICKS
    check();act('click',x,y);CLICKS+=1;time.sleep(delay)
def text(lines):return '|'.join(l['t'].replace(' ','').replace('／','/') for l in lines)
def num(box):return game.read_num(box,grab=False)
from strategy import plan
ENHANCED = False
VERIFY_SELECTION = True

def pick_cards(idx, before):
    if VERIFY_SELECTION:
        return game.select(idx, before=before)
    # The caller already checked the hand twice and validated every index.
    for i in sorted(idx):
        c = before[i-1]
        click(c['x'], c['y'], .13)
    time.sleep(.36)

def hand_size(lines):
    # Below the cards, away from the round counter and the draw pile.
    for line in lines:
        if abs(line['cx']-965) <= 80 and 980 <= line['cy'] <= 1030:
            match = re.fullmatch(r'(\d{1,2})/(\d{1,2})',text([line]))
            if match and 5 <= int(match[1]) <= int(match[2]) <= 12:
                return int(match[1])

def confident(cards, expected=None):
    return (len(cards) >= 5 and (expected is None or len(cards) == expected)
            and all(c['rank_conf'] >= .8 and c['suit_conf'] >= .6 for c in cards))

def verify_target(box, first, previous, full=None):
    from target_guard import confirmed_target
    value=confirmed_target(first,lambda:game.read_num(box,grab=True),previous,full,log)
    if value is None:
        raise SystemExit('目标分未确认')
    return value

def check_action(action, idx, size, discards):
    if (action not in ('play','discard') or not 1 <= len(idx) <= 5
            or any(type(i) is not int or not 1 <= i <= size for i in idx)
            or len(set(idx)) != len(idx) or (action == 'discard' and discards < 1)):
        raise SystemExit('选牌指令异常，未点击')

def hand(st,ls):
    status,_=game.status(ls);rnd=status.get('round') or st.get('banner')
    if not rnd:raise SystemExit('回合未识别')
    if st.get('selecting'):
        reset=next((l for l in ls if l['t'].strip()=='重置' and abs(l['cx']-350)<65 and abs(l['cy']-810)<40),None)
        if reset:
            log('选牌异常，重置后重新识别')
            click(reset['cx'],reset['cy'])
        st.pop('selecting');save(st)
        return
    a,h=game.hand()
    expected=hand_size(ls)
    reset_btn=next((l for l in ls if l['t'].strip()=='重置' and abs(l['cx']-350)<65 and abs(l['cy']-810)<40),None)
    if not confident(h,expected):
        # 若因残留抬起牌导致识别不确定，先自动点一次重置落回再读
        if reset_btn and any(c['selected'] for c in h) and st.get('reset_tried',0)<2:
            st['reset_tried']=st.get('reset_tried',0)+1;st['unsure']=0;save(st)
            log('检测到残留抬起牌，点击重置后重新识别')
            click(reset_btn['cx'],reset_btn['cy']);return
        st['unsure']=st.get('unsure',0)+1  # cards still dealing in: re-read a few times before giving up
        if st['unsure']<8:time.sleep(.8);return
        log('手牌识别',len(h),'界面张数',expected,'低置信位置',
            [(i,c['rank_conf'],float(c['suit_conf'])) for i,c in enumerate(h,1)
             if c['rank_conf']<.8 or c['suit_conf']<.6])
        raise SystemExit('手牌不确定')
    st['unsure']=0
    if any(c['selected'] for c in h):
        if reset_btn and st.get('reset_tried',0)<2:
            st['reset_tried']=st.get('reset_tried',0)+1;save(st)
            log('检测到已选牌残留，点击重置后重新识别')
            click(reset_btn['cx'],reset_btn['cy']);return
        raise SystemExit('已选牌，检查状态')
    st['reset_tried']=0
    cards=[c['card'] for c in h]
    if st.get('cur_round')!=rnd:
        st.update(cur_round=rnd,disc=st['max_disc'],plays=st['max_plays'],pred=0,seen=[])
    for key,target in [('plays','plays'),('discards','disc')]:
        if status.get(key,'').isdigit() and 0<=int(status[key])<=7:
            st[target]=int(status[key])
    if st['plays']<1:raise SystemExit('无出牌次数')
    me=num((1576,137,1656,177))
    r,n=rnd.split('/')
    box=(1803,137,1900,177)
    opp=num(box)
    # A boss can exceed the previous target by several times. Never synthesize a score.
    if st.get('verified_round') != rnd or opp != st.get('verified_target'):
        previous=st.get('verified_target') if st.get('verified_round')!=rnd else None
        opp=verify_target(box,opp,previous,status.get('opp'))
        st.update(verified_round=rnd,verified_target=opp)
        log('目标已核对',rnd,opp)
    if me is None or me!=st.get('pred',0):
        check_me=game.read_num((1576,137,1656,177),grab=True)
        if me is None or check_me!=me:raise SystemExit('我方分数未确认')
    if me>=opp:
        st['won_wait']=st.get('won_wait',0)+1  # win screen still animating in: wait, but never silently forever
        if st['won_wait']>10:raise SystemExit('分数异常（我方>=对方但没出胜利画面）')
        time.sleep(1.2);return
    st['won_wait']=0
    st['last_play']=st['plays']==1
    st['targets'].setdefault(n,{})[r]=opp
    if ENHANCED:
        if st.get('balance_round') != rnd:
            money = game.money()
            st['money'] = money if money is not None and 0 <= money <= 150 else None
            st['balance_round'] = rnd
        import es_play
        if not st.get('seen'):
            st['base_hand'] = max(1,len(cards)-sum(k['name']=='特权' for k in st['knowers']))
            st['max_plays'] = st['plays']
        action,idx,best=es_play.choose(cards,st,opp-me)
    else:
        action,idx,best=plan(cards,st,opp-me)
    check_action(action,idx,len(cards),st["disc"])
    log(rnd,me,'/',opp,'出弃',st['plays'],st['disc'],' '.join(cards),best['牌型'],best['分数'],action,idx)
    check()
    again=game.hand(False)[1]
    if (not confident(again,len(cards)) or any(c['selected'] for c in again)
            or [c['card'] for c in again]!=cards):
        raise SystemExit('手牌变化')
    st['selecting']=True;save(st)
    pick_cards(idx, again)
    st.pop('selecting')
    if action=='play':
        click(*game.PLAY_BTN,.2)
        un_used=len(idx)-len(best['计分牌'])
        for k in st['knowers']:
            if k['name']=='双射之冠' and best['牌型'] in ('成对','双发','三方','三二互证','四家族'):k['red']=k.get('red',0)+8
            if k['name']=='饱和集' and len(best['计分牌'])==5:k['red']=k.get('red',0)+4
            if k['name']=='孤行之冠' and un_used>0:k['red']=k.get('red',0)+4*un_used
            if k['name']=='稳定结构' and un_used==2:k['red']=k.get('red',0)+10
        st['pred']=me+best['分数'];st['plays']-=1
        st.setdefault('played',{});st['played'][best['牌型']]=st['played'].get(best['牌型'],0)+1
    else:
        click(*game.DISC_BTN,.2);st['disc']-=1
    st.setdefault('seen',[]).extend(cards[i-1] for i in idx)
    st['last_discards']=st['disc'];save(st)
    time.sleep(2.6 if action=='play' else 1.0)  # hand() re-reads if cards are still moving
def displayed_price(lines, x, y):
    # Full-screen OCR can read a 5 that the small thresholded crop misreads as 1.
    digits = []
    for line in lines:
        if abs(line['cy'] - y) > 12:
            continue
        label = line['t'].replace(' ', '')
        # OCR often combines the price, button divider and label into "5|购买".
        merged = label.endswith('购买')
        if abs(line['cx'] - (x if merged else x-22)) > (20 if merged else 14):
            continue
        match = re.fullmatch(r'值?([1-9]|1[0-8])(?:[|丨]购买)?', label)
        if match:
            digits.append(int(match[1]))
    return digits[0] if len(digits) == 1 else None

def settled_balance(expected):
    # A lager upgrade hides the whole shop for several seconds. Never
    # infer a purchase merely because the offer is absent mid-animation.
    balance=game.money()
    for delay in (.9, .8, .8, 1.0, 1.0):
        if balance==expected:
            return balance
        time.sleep(delay)
        check()
        balance=game.money()
    return balance

def shop(st,ls):
    if ENHANCED and re.fullmatch(r'(?:[1-9]|1[0-3])/14',st.get('cur_round') or ''):
        import es_shop
        return es_shop.shop(st)
    import market,auto
    for turn in range(7):
        check()
        ls=look.look()[0];t=text(ls)
        if '桌边服务' not in t or '下一回合' not in t or '领取' in t or '确认' in t:return False
        money=game.money()
        count=re.search('知情者([0-9])/([0-9])',t)
        if count and int(count[1])==len(st['knowers'])+1 and st.get('pending'):  # bought, but the script was stopped before recording it
            st['knowers'].append(st['pending']);log('补记知情者',st['pending']['name']);st['pending']=None
        while count and int(count[1])>len(st['knowers']):  # unknown extra knower: keep a placeholder so play goes on
            st['knowers'].append(dict(id='named',name='未知知情者'));log('补记未知知情者')
        if count and int(count[1])<len(st['knowers']):st['knowers']=st['knowers'][:int(count[1])];log('知情者按屏幕修正',count[1])
        if count and int(count[1])!=len(st['knowers']):
            log('知情者数量不符',t);return False
        if count:st['slots']=int(count[2])
        save(st)
        rows=market.offers(st,ls)
        if ENHANCED:rows=market.select_lagers(st,rows)
        log('商店',money,[l['t'] for l in ls if min(abs(l['cy']-309),abs(l['cy']-531))<10],[(r[0],r[1]) for r in rows])
        if money is None:time.sleep(.8);money=game.money()  # label sometimes unreadable right after a purchase
        if money is None and turn>0:return True  # already shopped this round: just go on to the next round
        if money is None or money>150:log('停止，钱读不到',money);return False
        for w,n,x,y,rec in rows:
            local=auto.price((x,y))
            full=displayed_price(ls,x,y)
            if full and local not in (99,full):
                log('价格不一致，跳过',n,full,local)
                continue
            cost=full or local
            if cost==99:
                log('价格未识别，跳过',n)
                continue
            if not market.affordable(w,cost,money,rec,bool(count)):continue
            verify=look.look()[0]
            if not any(row[1:4]==(n,x,y) for row in market.offers(st,verify)) or '下一回合' not in text(verify):return False
            if displayed_price(verify,x,y) not in (None,cost):
                log('价格不一致，跳过',n)
                continue
            st['pending']=rec;save(st)  # remembered in case we are stopped before the purchase is recorded
            click(x,y,1.25)
            after=settled_balance(money-cost)
            if after!=money-cost:log('交易待核实',money,n,cost,after);return False
            if rec:
                st['knowers'].append(rec)
            else:
                h,b,r=market.LAGER[n];a,c=st['levels'].get(h,advise.BASE[h]);st['levels'][h]=[a+b,c+r]
            st['pending']=None;st.setdefault('owned',[]).append(n);save(st);log('买入',n,cost,after,rec)
            break
        else:
            if market.should_reroll(st, money, turn, count_known=bool(count)) and any(l['t'].strip()=='更换' and abs(l['cx']-748)<25 for l in ls):
                click(748,967,1.55)
                if game.money()==money:log('更换未确认');return False
                for k in st['knowers']:
                    if k['name']=='好事之徒':
                        k['blue']=k.get('blue',0)+20;k['mult']=round(k.get('mult',1.0)+.1,2)
                save(st)
                continue
            return any(l['t'].replace(' ','')=='下一回合' and abs(l['cx']-1203)<25 and abs(l['cy']-967)<20 for l in ls)
    return False

def run():
    st=advise.load_state();idle=time.monotonic()
    while time.monotonic()-idle<24:
        check();ls=look.look()[0];t=text(ls)
        if '购买铁币' in t or '补充' in t or '行程不足' in t:
            b=next((l for l in ls if l['t'].strip()=='取消'),None)
            if b:click(b['cx'],b['cy'])
            return log('停止，补充提示')
        # 难度 1~3 通关结算页无“回合”字样且无红藤尽头按钮，普通回合小胜页含“回合”交由下方分支跳过
        if '竞秘失败' in t or ('竞秘成功' in t and '回合' not in t) or '领取奖励' in t or '重新挑战' in t or '红藤尽头' in t or '结算' in t:
            return log('停止，结算',t[:250])
        if '桌边服务' in t and '下一回合' in t:
            if not shop(st,ls):return
            click(1203,967,1.3)
        elif '回合开始' in t and '对手得分' in t:
            m=re.search(r'回合(\d+/\d+)',t)
            if m:st['banner']=m[1]
            click(960,300,.9)
        elif '剩余出牌次数' in t or ('胜利奖励' in t and '秘密线索' in t):
            for k in st['knowers']:
                if k['name']=='苦修' and st['disc']>=3:k['mult']=round(k.get('mult',1)+.3,2)
            save(st)
            log('胜利',st.get('cur_round'));click(960,250,1.0)  # clue/victory page: skip at once
        elif ('出牌' in t or '弃牌' in t) and ('对方' in t or '火漆' in t) and '回合' in t:
            hand(st,ls)
        else:
            time.sleep(.55);continue
        idle=time.monotonic()
    log('停止，无法确认界面',t[:300])
if __name__=='__main__':
    try:run()
    except SystemExit as e:log('停止',e)

