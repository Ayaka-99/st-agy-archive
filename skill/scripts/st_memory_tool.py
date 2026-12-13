#!/usr/bin/env python3
"""
Obsidian Archive — SillyTavern local memory worldbook CLI tool.
License: MIT (see LICENSE in repository root).

Capabilities:
  - 100% standalone original 4-sheet Obsidian Archive default template
    (works out-of-the-box without installing any other database extension).
  - Interoperability with existing user templates & worldbook schemas:
      1. Optional --preset <name_or_json_path>
      2. Chat-level TavernDB_ACU_InternalSheetGuide override (floor 0)
      3. User's own saved profile template in SillyTavern settings.json
      4. Built-in original Obsidian Archive default template
  - Writes clean TavernDB-ACU-* World Info entries and disabled checkpoint
    (TavernDB-ACU-AgyMeta) while preserving all unrelated entries untouched.
  - Native RUBY Analyzer shujuku-provider interoperability (writes within
    [charBook, chatBook] scope and stamps TavernDB_ACU_AgySync boundary).
  - Automatic chat script detection (zh-Hans / zh-Hant / en) & compliance guard.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path
from typing import Any

def resolve_default_st_root() -> Path:
    env_val = os.environ.get("ST_ROOT") or os.environ.get("SILLYTAVERN_ROOT")
    if env_val:
        return Path(env_val).expanduser()
    for candidate in (Path.home() / "SillyTavern", Path.cwd()):
        if (candidate / "data").is_dir() and (candidate / "public").is_dir():
            return candidate
    return Path.home() / "SillyTavern"


DEFAULT_ST_ROOT = resolve_default_st_root()
DEFAULT_USER_DIR = "default-user"
AGY_BOOK_PREFIX = "AGY记忆-"
LEGACY_AGY_ENTRY_PREFIX = "AGY-"
ACU_ENTRY_PREFIX = "TavernDB-ACU-"
AGY_META_COMMENT = "TavernDB-ACU-AgyMeta"
CHAT_BOUNDARY_KEY = "TavernDB_ACU_AgySync"
SHUJUKU_NAMESPACE = "shujuku_v120__userscript_settings_v1"
SHUJUKU_PREFIX = "shujuku_v120"
MAX_BACKUPS_PER_BOOK = 10

# Noise block patterns stripped during chat inspection (story prose is preserved).
NOISE_TAG_PATTERNS = [
    re.compile(r"<think[a-zA-Z0-9_-]*\b[^>]*>.*?</think[a-zA-Z0-9_-]*>", re.DOTALL | re.IGNORECASE),
    re.compile(r"<thinking\b[^>]*>.*?</thinking>", re.DOTALL | re.IGNORECASE),
    re.compile(r"<thought\b[^>]*>.*?</thought>", re.DOTALL | re.IGNORECASE),
    re.compile(r"<self_check\b[^>]*>.*?</self_check>", re.DOTALL | re.IGNORECASE),
    re.compile(r"<style\b[^>]*>.*?</style>", re.DOTALL | re.IGNORECASE),
    re.compile(r"<script\b[^>]*>.*?</script>", re.DOTALL | re.IGNORECASE),
    re.compile(r"<options\b[^>]*>.*?</options>", re.DOTALL | re.IGNORECASE),
    re.compile(r"<UpdateVariable\b[^>]*>.*?</UpdateVariable>", re.DOTALL | re.IGNORECASE),
    re.compile(r"<立绘>.*?</立绘>", re.DOTALL),
    re.compile(r"<!--.*?-->", re.DOTALL),
]
WRAPPER_TAG_PATTERN = re.compile(r"</?(?:game|content|narrative|story)\b[^>]*>", re.IGNORECASE)
HEAVY_HTML_DETAILS_PATTERN = re.compile(r"<details\b[^>]*>.*?</details>", re.DOTALL | re.IGNORECASE)
EXCESS_BLANK_LINES = re.compile(r"\n{3,}")

# Disjoint high-frequency Simplified-only vs Traditional-only Chinese characters
# used to detect chat script and prevent cross-script leakage.
HANS_ONLY_CHARS = set(
    "这们说对为时来里发让还个会过从进经现关开听点头脸边间样觉话认请谢欢爱应该动体声气"
    "问东东西张长车门马鸟鱼风电书画写读语词义记识计议论试证评诚调谈课谁诸诺读变"
    "让讲许设访证评识诉词译试诗诚话诞询详语误说请诸诺读课调谁谈谋谓谜谢谨谱"
    "车轨轩转轮软轻较载辅辆辈辉辑输辖辙"
    "门闪闭问闯闲间闷闸闹闻闽阀阁阅阉阎阐阔"
    "马驭驯驰驱驳驴驶驷驸驹驻驼驾驿骂骄骆骇验骏骑骗骚骤"
    "风飒飓飘飙飞饥饭饮饰饱饲饶饺饼饵养饿馁余馅馆馈馋馏馒"
    "长张账胀帐师帅带帮帧席常干并广庄庆床应庙庞废度座庭康庸廉廊"
    "见观规视览觉觊觋觌觎觏觐觑贝贞负贡财责贤败账货质贩贪贫贬购贮贯贰贱贳贴贵贶贷贸费贺贻贼贽贾贿赀赁赂赃资赅赆赇赈赉赊赋赌赍赎赏赐赒赕赔赗赖赙赘赚赛赜赝赞赠赡赢赣"
    "国园围图团圆圈圣场坏块坚坛坝坞坟坠坡坤坦坪坯坳坷"
    "实宝宠审客室宫宪害宴家容宽宾宿寂寄密富寒寝察寡寥寨"
    "专业丛东丝丢两严丧个丰临为丽举么义乌乐乔习乡买乱争于亏云亚产亩亲亵亿仅仆仇今介仍从仓仔他仗付仙"
    "价众优伙伟传伤伦伪伯伴伸似但位低住体何余佛作你佣佩佬佯佳使侄例侍供依侠侦侧侨侪侬侮侯侵便促俄俊"
    "儿兑党兰兴兹养兽内冈册写军农冠冢冬冯冰冲决况冷冻净凄准凉凌减凑凛凝几凤凭凯凰凳凶凸凹出击函凿"
    "划刘则刚创初删判利别刮到制刷券刺刻剂剃削前剑剔剖剥剧剩剪副割剽剿"
    "力劝办务动励劲劳势勋勉勒勘勤勰"
    "华协单卖卫印却卷厂厅历厉压厌厕厘厚原厢厦厨厩"
    "发变叙叠叶号叹叽吁吃合吊同后吐向吓吕吗君吝吞吟吠否吧含听启吴吵吸吹吻吼呀呆呈告呐呕员呛呜"
    "国图团圆圣在场块坚报执扩扫扬扰批找承技抄把抑抓投抗折抚抛抢护报披抬抱抵抹押抽拂担拆拉拌拍拐拒拓拔拖拘拙招拜拟拢拣拥拦拧拨择括拭拯拱拳拷拼拾拿持挂指按挑挖挨挪挫振挺挽捆捉捍捏捐捕损捡换捣捧据捶捷捻掀掂扫授掉掌排掖掘掠探接控推掩措掰掷掸掺揉描提插揖扬换握揣援搀搁搂搅搏搓搜搞搬搭携摄摆摇摊摔摘摧摩摸撑撒撕撞撤撩撬播撮撰撵撼擂擅操擎擒擘"
    "无既旧早时旷旺昂昆昌明昏易昔星映春昧昨昭是显晃晋晒晓晕晚昼晟晦晨普景晰晴晶智暂暇暑暖暗暂暮暴"
    "术机杀杂权条来杨杰松板极构析林果枝枢枪枫枯架柏某染柔柜柠查柬柯柱柳柴标栈栋栏树栖栗校株样核根格栽桂桃框案桌桐桑桓桔档桥桦桧桩桶梁梅梦梧梨梭梯械梳检棉棋棍棒棕枣棘棚森棱棵棺椅植椎椒椰椭楼概榄榆榈槽樊樟模横樱橱檀檐"
    "欢欧欲欺款歇歉歌叹步武歧歪岁历归死歼殃残殒殇殓殡"
    "气氢氧氨氮氯水永汇汉汗污江池汤汪汰汲汹汽沁沃沈沉沐沙沛沟没沥沦沧沪沫沮河沸油治沼沾沿况泄泉泊泌法泛泡波泣泥注泪泰泳泽泾洁洋洒洗洛洞津洪洲活洼洽派流浅浆浇浊测济浑浓浙浚浜浣浦浩浪浮浴海浸涂涅消涉涌涎涕涛涝涞涟涡涣涤润涧涨涩涪涮涯液涵涸淀淄淅淆淋淌淑淘淡淤净凌沦淫淬淮深淳混淹添清渊渍渎渐渔渗渠渡渣渤温港游渺湃湍湖湘湛湾湿溃溅溉源溜溢溪溯溶溺满滤滥滨滩滴滚漂漆漏演漠漫漱涨漾潇潋潍潜潘潞潮澄澈澎澜澡泽澳激濒瀑灌"
    "灯灵灶灸灾灿炉炊炎炒炕炔炖炙炜炫炬炭炮炯炳炸点炼炽烁烂烃烈烘烙烛烟烤烦烧热烯烷烹烽焊焕焖焘焙焚焦焰然煌煎煞煤照煮煽熄熊熏熔熙熟熨熬燃燎燕燥爆"
    "爱爷牍牵牺犊状犹狂狈狄狐狗狙狞狠狡独狭狮狰狱猎猫献猴猾猿"
    "环现玲珊珍珠班理琐琴琵琶瑞瑟瑰瑶璃"
    "电画畅畴疗疖疫疮疯疱疲疼疾病症痈痉痒痕痘痛痢痪痰痴痹瘟瘤瘦瘫癫癣"
    "盐监盖盘盛盟尽着睁睐睡督睦瞄瞬瞧瞩"
    "矫矶矾矿码砌砂研砖砚砍砾破砸砺础硕硅确碍碎碑碗碘碟碧碰碱碳碾磁磅磨磷礁"
    "礼社祈祖祝神祥票祭祷祸禁禅福"
    "离秃秀私秋种科秒秘租秤秦秩积称移稀程稍税稚稳稻稿穆穗"
    "穷窃窍窑窜窝窥窦竞笔笋筑简筹签簿籍类粮粹精糊糕糖糟糠"
    "系紧纠红纤约级纪纬纯纲纳纵纷纸纹纺纽线练组绅细织终绊绍绎经绑绒结绕绘给绚绛络绝绞统丝绢绥继绩绪续绮绯绰绳维绵绶绷绸综绽绿缀缄缅缆缉缎缓缔缕编缘缚缝缠缩缴"
    "网罗罚罢羁罗"
    "义习翘翻耀老考者耍耐耗耕耘耻耽联聪声耸职聂听"
    "肃肆肉肋肌肖肘肚肛肝肠股肢肤肥肩肯育肺肾肿胀胁胃胆背胎胖脉脊脏脑脓脚脱脸腊腐腕腥腰腹腾腿膏肤胶脉脏脑腻腾"
    "舱舰艰艳艺节芦苇苍苏苑苔苗若苦英苹范茄茅茎茧荐草荒荣药荷获莹莺莽菇菊菌菜菩菱菲萃萄萌萍萎萝萤营萧萨落著葛葡董葫芦葬葱葵蒂蒋蒙蒜蒸蓄蓉盖蓑蓝蓟蓬蔑蔓蔗蔚蔡蔬蔷蔼蔽蕉蕊蕴蕾薄薪薯藏藓"
    "虽虾蚀蚁蚂蚊蚕蚓蚜蚝蚬蛊蛋蛙蛛蛟蛤蛭蛮蛰蜕蜗蜡蝇蝉蝎蟹蠢"
    "补表衬衰衷袁袋袍袖袜被袭裁裂装裤裕裙裤褐褪"
    "观规觅视览觉"
    "触解誉誊计订认讥议讨让训讯记讲讳讴讶许讹论讼讽设访诀证评诅识诈诉诊词诏译诒试诗诚诛话诞询诣该详语误诱诲说诵请诸诺读诽课谁调谅谈谊谋谌谍谎谐谓谚谜谢谣谤谦谨谩谬谭谱"
    "贞负贡财责贤败账货质贩贪贫贬购贮贯贰贱贴贵贷贸费贺贼贾贿赁赂赃资赋赌赎赏赐赔赖赘赚赛赞赠赡赢"
    "赶起趁超越趋趟趣"
    "跃践踊踌踏踪蹄蹈"
    "躯车轧轨轩转轮软轰轻载较辅辆辈辉辑输辖"
    "辞辩农边辽达迁过迈运近返还这进远违连迟迹适选逊递途逗通逛逝逞速造逢逻逼逾遁遇遍道遗遭遮遵迁"
    "邓郑邻郁郊郎郡部郭邮都鄂乡"
    "酿酱释里重野量金鉴针钉钊钓钏钗钒钙钛钝钞钟钠钡钢钣钥钦钧钨钩钮钱钳钻铁铂铃铅铆钵钹铀钾铁铂铃铅铆钩钮钱钳钻钾铁铃铅铁铜铭银铸铺链销锁锄锅锋锌锐错锚锡锣锤锥锦锭键锯锰错钱锦锡错锅键锻镀镇镜镐镍镰"
    "长门闪闭问闯闲间闷闸闹闻阁阅阐阔"
    "队阳阴阵阶阻阿附际陆陈陋陌降限陕院除陨险陪陵陶陷隅隆随隐隔障"
    "难雏雕"
    "雾霁雳霭灵静"
    "韩韵页顶顷项顺须顽顾顿颁颂预颅领颇颈颉颊颐频颓颖颗题额颜愿颠类顾颤显"
    "风飘飙飞食饥饭饮饰饱饲饶饺饼养饿余馅馆馈馋"
    "马驱驳驶驻驼驾骂骄骆骇验骏骑骗骚骤"
    "鱼鲁鲍鲜鲤鲸鳄"
    "鸟鸣鸡鸦鸭鸿鸽鹅鹏鹤鹰"
    "盐麦麻黄齐齿龄龙龟"
    "区与学当总结纪录剧际战斗选择决标准状态系统设备资料讯息处理独立联系关系复杂简单变化历史记忆预设档案条目范围线索敌对盟友组织势力领域区域"
)

HANT_ONLY_CHARS = set(
    "這們說對為時來裡發讓還個會過從進經現關開聽點頭臉邊間樣覺話認請謝歡愛應該動體聲氣"
    "問東張長車門馬鳥魚風電書畫寫讀語詞義記識計議論試證評誠調談課誰諸諾變"
    "講許設訪訴譯詩誕詢詳誤謀謂謎謹譜"
    "軌軒轉輪軟輕較載輔輛輩輝輯輸轄轍"
    "閃閉闖閒悶閘鬧聞閩閥閣閱閹閻闡闊"
    "馭馴馳驅駁驢駛駟駙駒駐駝駕驛罵驕駱駭驗駿騎騙騷驟"
    "颯颶飄飆飛飢飯飲飾飽飼饒餃餅餌養餓餒餘餡館饋饞餾饅"
    "賬脹帳師帥帶幫幀廣莊慶應廟龐廢"
    "見觀規視覽覷貝貞負貢財責賢敗貨質販貪貧貶購貯貫貳賤貼貴貸貿費賀貽賊賈賄賃賂贓資賑賒賦賭贖賞賜賠賴贅賺賽贗贊贈贍贏贛"
    "國園圍圖團圓圈聖場壞塊堅壇壩塢墳墜"
    "實寶寵審憲賓寢寡"
    "專業叢絲丟兩嚴喪豐臨麗舉麼烏樂喬習鄉買亂爭虧雲亞產畝親億僅僕從倉"
    "價眾優夥偉傳傷倫偽偵側僑儂"
    "兒兌黨蘭興茲獸岡冊寫軍農"
    "凍淨淒準凜憑凱兇擊鑿"
    "劃劉則剛創刪別劑劍剝劇"
    "勸辦務勵勁勞勢勳"
    "華協單賣衛卻廠廳歷厲壓厭廁"
    "敘疊葉號嘆嘰籲嚇嗎嗎嗆嗚"
    "報執擴掃揚擾撫拋搶護擁攔擰撥擇損撿換搗據授採擱摟攪攝擺搖攤摔摘摧撐撒撕撞撤撩撬播撰撼擂擅操"
    "無舊曠顯曬曉暈晝暫"
    "術機殺雜權條楊傑極構槍楓櫃查標棧棟欄樹棲樣核檔橋樺檜樁夢檢樓概欖榆槽橫櫻櫥"
    "歐歡欲歲歸殲殘殞殤殮殯"
    "漢汙湯洶溝瀝淪滄滬澤潔灑洛津窪漿澆濁測濟渾濃浜漲澀涯涵澱淋淨淵漬漁滲渡溫遊灣濕潰濺溉濫灘滾漏演漢漫潛潮澄澈瀾澡澤激瀕瀑灌"
    "燈靈灶災燦爐炊炫炮點煉熾爍爛烴烘燭煙煩燒熱烯烹焊煥燜焚焦焰煌煞煽熄熏熔熙熨燃燥"
    "愛爺牽犧犢狀猶狹獅猙獄獵貓獻"
    "環瑣瑤"
    "暢疇療瘡瘋癢癱癬"
    "鹽監蓋盤盡睜"
    "矯礦碼磚硯礫礙碎確"
    "禮禱禍禪"
    "離種積稱稅穩"
    "窮竊竅窯竄窩窺竇競筆築簡籌簽簿籍類糧"
    "緊糾紅纖約級紀緯純綱納縱紛紙紋紡紐線練組紳細織終絆紹繹綁絨結繞繪給絢絳絡絕絞統絲絹綏繼績緒續綺緋綽繩維綿綬繃綢綜綻綠綴緘緬纜緝緞緩締縷編緣縛縫纏縮繳"
    "網羅罰罷羈"
    "義習翹職聯聰"
    "肅腸膚腎腫脹脅膽脈臟腦腳脫臘腕騰"
    "艙艦艱艷藝節蘆葦蒼蘇苑蘋果范薦荒榮藥荷獲瑩鶯菇菜葦萌萎蘿螢營蕭薩落著葛蔥葵蒙蒜蒸蓄蓋藍薊蓬蔑蔓蔗蔚蔬薔藹蔽蕉蕊蘊蕾薄薪薯藏蘚"
    "雖蝦蝕蟻螞蠶蠱蠻蟄蛻蠟蠅蟬蠍蟹"
    "補襯裝褲"
    "觸譽謄訂譏討訓訊諱謳訝訛訟諷訣詛詐診詔誅詣誘誨誦誹諒誼諜謊諧諺謠謗謙謾謬"
    "趕趨躍踐踴躊蹤"
    "軀轟"
    "辭辯農遼達遷邁運返遠違連遲適選遜遞途通逛逝逞速造逢邏逼逾遁遇遍遺遭遮遵"
    "鄧鄭鄰鬱郎郵鄉"
    "釀醬釋鑒針釘釣鈔鐘鋼鑰欽鉤鈕錢鉗鑽鐵鈴鉛銅銘銀鑄鋪鏈銷鎖鋤鍋鋒銳錯錨錫鑼錘錐錦錠鍵鋸鍛鍍鎮鏡鐮"
    "隊陽陰陣階阻際陸陳陋降陝險陪隕隨隱隔障"
    "難雛雕"
    "霧霽靂靄靜"
    "韓韻頁頂頃項順須頑顧頓頒頌預顱領頗頸頰頤頻頹穎顆題額顏願顛類顫"
    "魯鮑鮮鯉鯨鱷"
    "鳴雞鴉鴨鴻鴿鵝鵬鶴鷹"
    "麥黃齊齒齡龍龜"
    "區與學當總結紀錄劇際戰鬥選擇決標準狀態系統設備資料訊息處理獨立聯繫關係複雜簡單變化歷史記憶預設檔案條目範圍線索敵對盟友組織勢力領域區域"
)
# Ensure strict disjointness
_OVERLAP = HANS_ONLY_CHARS & HANT_ONLY_CHARS
HANS_ONLY_CHARS -= _OVERLAP
HANT_ONLY_CHARS -= _OVERLAP


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def utc_now_ms() -> int:
    return int(datetime.datetime.now(datetime.timezone.utc).timestamp() * 1000)


def get_paths(st_root: Path, user_dir: str) -> dict[str, Path]:
    user_root = st_root / "data" / user_dir
    return {
        "st_root": st_root,
        "user_root": user_root,
        "chats_dir": user_root / "chats",
        "worlds_dir": user_root / "worlds",
        "backups_dir": user_root / "worlds" / ".agy-backups",
        "settings_file": user_root / "settings.json",
        "sync_state_file": st_root / "public" / "scripts" / "extensions" / "third-party" / "agy-memory-sync" / "sync-state.json",
    }


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def atomic_write_json(path: Path, data: Any, indent: int = 2) -> None:
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=indent) + "\n")


def sanitize_filename_part(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", name).strip()
    if not cleaned:
        raise ValueError("Cannot derive a non-empty worldbook filename from empty name")
    return cleaned


def clean_message_text(raw: str) -> str:
    text = raw
    for pat in NOISE_TAG_PATTERNS:
        text = pat.sub("", text)

    def _clean_details(match: re.Match[str]) -> str:
        block = match.group(0)
        if len(block) > 600 or "<div" in block.lower() or "<table" in block.lower() or "<svg" in block.lower():
            return "[状态栏/折叠HTML已省略]"
        return block

    text = HEAVY_HTML_DETAILS_PATTERN.sub(_clean_details, text)
    text = WRAPPER_TAG_PATTERN.sub("", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = EXCESS_BLANK_LINES.sub("\n\n", text)
    return text.strip()


def detect_script(texts: list[str]) -> dict[str, Any]:
    """Detect whether chat prose is Simplified Chinese, Traditional Chinese, English, or mixed."""
    hans_hits = 0
    hant_hits = 0
    cjk_count = 0
    latin_count = 0
    for chunk in texts:
        for ch in chunk:
            code = ord(ch)
            if 0x4E00 <= code <= 0x9FFF:
                cjk_count += 1
                if ch in HANS_ONLY_CHARS:
                    hans_hits += 1
                elif ch in HANT_ONLY_CHARS:
                    hant_hits += 1
            elif ("A" <= ch <= "Z") or ("a" <= ch <= "z"):
                latin_count += 1

    if cjk_count >= 20 or cjk_count >= latin_count:
        if hans_hits > 0 and (hant_hits == 0 or hans_hits >= hant_hits * 2):
            script = "zh-Hans"
            instruction = (
                "STRICT LANGUAGE RULE: The chat prose is Simplified Chinese (简体中文). "
                "ALL cell values, summaries, character descriptions, locations, relationships, and quoted dialogues "
                "MUST be written strictly in Simplified Chinese (简体中文). Do NOT output Traditional Chinese characters."
            )
        elif hant_hits > 0 and (hans_hits == 0 or hant_hits >= hans_hits * 2):
            script = "zh-Hant"
            instruction = (
                "STRICT LANGUAGE RULE: The chat prose is Traditional Chinese (繁體中文). "
                "ALL cell values, summaries, character descriptions, locations, relationships, and quoted dialogues "
                "MUST be written strictly in Traditional Chinese (繁體中文). Do NOT output Simplified Chinese characters."
            )
        else:
            script = "zh-mixed"
            instruction = (
                "LANGUAGE RULE: Mirror the exact Chinese script used in the chat prose "
                "(Simplified Chinese for Simplified passages, Traditional Chinese for Traditional passages)."
            )
    elif latin_count >= 40:
        script = "en"
        instruction = "LANGUAGE RULE: Chat prose is English. Write all summary cell values in English."
    else:
        script = "unknown"
        instruction = "LANGUAGE RULE: Mirror the exact language and script of the chat prose."

    return {
        "detected_script": script,
        "stats": {
            "cjk_chars": cjk_count,
            "latin_chars": latin_count,
            "hans_hits": hans_hits,
            "hant_hits": hant_hits,
        },
        "output_language_instruction": instruction,
    }


def check_script_compliance(
    sheets_payload: dict[str, Any],
    expected_script: str,
    max_foreign_hits: int = 1,
) -> list[str]:
    """Return list of leaked foreign-script chars if expected_script is zh-Hans or zh-Hant."""
    if expected_script not in ("zh-Hans", "zh-Hant"):
        return []
    forbidden = HANT_ONLY_CHARS if expected_script == "zh-Hans" else HANS_ONLY_CHARS
    leaked: list[str] = []
    for sheet_spec in sheets_payload.values():
        rows = sheet_spec.get("rows", []) if isinstance(sheet_spec, dict) else []
        for row in rows:
            if not isinstance(row, dict):
                continue
            for col_k, val in row.items():
                if col_k == "_aliases":
                    vals = val if isinstance(val, list) else []
                else:
                    vals = [val]
                for item in vals:
                    if not isinstance(item, str):
                        continue
                    for ch in item:
                        if ch in forbidden:
                            leaked.append(ch)
    if len(leaked) > max_foreign_hits:
        return leaked
    return []


def load_chat_jsonl(chat_path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if not chat_path.is_file():
        raise FileNotFoundError(f"Chat file not found: {chat_path}")
    raw_lines = [line for line in chat_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not raw_lines:
        raise ValueError(f"Chat file is empty: {chat_path}")
    header = json.loads(raw_lines[0])
    if not isinstance(header, dict):
        raise ValueError(f"Invalid JSONL header in {chat_path}")
    messages = [json.loads(line) for line in raw_lines[1:]]
    return header, messages


def read_worldbook(book_path: Path) -> dict[str, Any] | None:
    if not book_path.is_file():
        return None
    data = json.loads(book_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("entries"), dict):
        raise ValueError(f"Invalid worldbook format (missing 'entries' object): {book_path}")
    return data


def book_has_acu_entries(book_data: dict[str, Any] | None) -> bool:
    if not book_data:
        return False
    for entry in book_data.get("entries", {}).values():
        if not isinstance(entry, dict):
            continue
        comment = str(entry.get("comment", "")).strip()
        if comment.startswith(ACU_ENTRY_PREFIX) and not comment.startswith("ACU-[") and not comment.startswith("外部导入-"):
            return True
    return False


def extract_agy_meta_from_book(book_data: dict[str, Any] | None) -> dict[str, Any] | None:
    if not book_data:
        return None
    for entry in book_data.get("entries", {}).values():
        if not isinstance(entry, dict):
            continue
        comment = entry.get("comment")
        if comment in (AGY_META_COMMENT, "AGY-Memory-Meta"):
            content = entry.get("content")
            if not isinstance(content, str) or not content.strip():
                raise ValueError(f"Corrupted {comment} entry: empty content")
            meta = json.loads(content)
            if not isinstance(meta, dict):
                raise ValueError(f"Corrupted {comment} entry: non-object JSON")
            return meta
    return None


def get_shujuku_boundary_from_messages(messages: list[dict[str, Any]]) -> int:
    """
    Matches RUBY/src/reader.js getShujukuBoundary() semantics, with one safeguard:
    floor 0 often holds only template metadata (TavernDB_ACU_ScopedConfig / TavernDB_ACU_InternalSheetGuide)
    before any summarization has happened. If floor 0 only has those config keys and no floor has
    actual data/sync keys, return -1 so we still summarize from floor 0.
    """
    config_only_keys = {
        "TavernDB_ACU_ScopedConfig",
        "TavernDB_ACU_InternalSheetGuide",
        "TavernDB_ACU_InternalSheetGuide__chatId",
    }
    for i in range(len(messages) - 1, -1, -1):
        m = messages[i]
        if not isinstance(m, dict):
            continue
        acu_keys = [k for k in m.keys() if k.startswith("TavernDB_ACU_")]
        if not acu_keys:
            continue
        if i == 0 and all(k in config_only_keys for k in acu_keys):
            continue
        return i
    return -1


# ---------------------------------------------------------------------------
# Shujuku Preset / Template Loading
# ---------------------------------------------------------------------------


def _parse_maybe_double_json(raw: Any) -> Any:
    cur = raw
    for _ in range(3):
        if isinstance(cur, str):
            s = cur.strip()
            if not s:
                return None
            cur = json.loads(s)
        else:
            break
    return cur


def _load_shujuku_storage_dict(settings_path: Path) -> dict[str, Any]:
    if not settings_path.is_file():
        return {}
    settings = json.loads(settings_path.read_text(encoding="utf-8"))
    ns = settings.get("extension_settings", {}).get("__userscripts", {}).get(SHUJUKU_NAMESPACE, {})
    return ns if isinstance(ns, dict) else {}


def build_original_default_template() -> dict[str, Any]:
    """
    Original MIT-licensed Obsidian Archive default 4-sheet schema.
    Used when no --preset, chat-level guide, or saved user template is present.
    Outputs standard TavernDB-ACU-* World Info layout for native ST & RUBY interop.
    """
    return {
        "mate": {
            "type": "obsidian_archive_default",
            "version": 1,
            "globalInjectionConfig": {
                "wrapperPlacement": {"position": "before_char", "depth": 2, "order": 99980},
                "readableEntryPlacement": {"position": "before_char", "depth": 2, "order": 99981},
            },
        },
        "sheet_world_state": {
            "uid": "sheet_world_state",
            "name": "当前局势与核心设定",
            "orderNo": 0,
            "content": [
                ["row_id", "当前时间", "当前地点", "核心目标与主线", "场景氛围与关键约束"],
            ],
            "sourceData": {
                "note": "仅保留一行当前最新状态，随剧情推进直接覆盖更新。",
                "initNode": "开局提炼当前时间、地点、核心目标与世界约束。",
                "updateNode": "每次剧情推进时间或地点发生变化时更新本行。",
            },
            "exportConfig": {
                "enabled": False,
                "injectIntoWorldbook": True,
            },
        },
        "sheet_characters": {
            "uid": "sheet_characters",
            "name": "人物档案",
            "orderNo": 1,
            "content": [
                ["row_id", "角色名", "身份与定位", "外貌与特征", "性格与核心动机", "与主角关系及态度", "当前状态与去向"],
            ],
            "sourceData": {
                "note": "记录所有重要登场角色；按角色名关键词触发，并生成常驻轻量索引。",
                "initNode": "为已登场的关键角色建档，保持客观简洁。",
                "insertNode": "新重要角色首次登场时新增一行。",
                "updateNode": "角色立场、关系、伤势或去向变化时原地更新，不重复建行。",
            },
            "exportConfig": {
                "enabled": True,
                "injectIntoWorldbook": True,
                "splitByRow": True,
                "entryName": "人物档案",
                "entryType": "keyword",
                "keywords": "角色名",
                "preventRecursion": True,
                "extraIndexEnabled": True,
                "extraIndexEntryName": "人物档案-索引",
                "extraIndexColumns": ["角色名", "身份与定位", "与主角关系及态度"],
                "extraIndexColumnModes": {},
                "entryPlacement": {"position": "before_char", "depth": 2, "order": 99982},
                "extraIndexPlacement": {"position": "before_char", "depth": 2, "order": 99983},
                "fixedPlacement": {"position": "before_char", "depth": 2, "order": 99982},
            },
        },
        "sheet_items_factions": {
            "uid": "sheet_items_factions",
            "name": "关键物品与约定",
            "orderNo": 2,
            "content": [
                ["row_id", "名称", "类型", "归属或涉及方", "核心作用或约定内容", "当前状态"],
            ],
            "sourceData": {
                "note": "记录对后续剧情有影响的重要道具、线索、组织势力或口头/书面约定。",
                "insertNode": "出现关键道具、秘密线索或明确约定时新增。",
                "updateNode": "道具消耗、转移或约定履约/破裂时更新状态。",
            },
            "exportConfig": {
                "enabled": False,
                "injectIntoWorldbook": True,
            },
        },
        "sheet_chronicle": {
            "uid": "sheet_chronicle",
            "name": "剧情编年史",
            "orderNo": 3,
            "content": [
                ["row_id", "事件编号", "时间点", "地点", "涉及人物", "事件经过与结果", "伏笔与后续影响"],
            ],
            "sourceData": {
                "note": "按时间顺序追加关键事件，编号如 E001、E002；仅追加新事件，不篡改既有历史。",
                "insertNode": "每段实质性剧情推进后提炼 1 条高密度记录，保留关键对白与结果。",
            },
            "exportConfig": {
                "enabled": True,
                "injectIntoWorldbook": True,
                "splitByRow": True,
                "entryName": "剧情编年史",
                "entryType": "constant",
                "keywords": "事件编号",
                "preventRecursion": True,
                "extraIndexEnabled": False,
                "entryPlacement": {"position": "before_char", "depth": 2, "order": 99985},
                "fixedPlacement": {"position": "before_char", "depth": 2, "order": 99985},
            },
        },
    }


def _extract_prompt_guidance(profile_settings: dict[str, Any]) -> dict[str, Any]:
    guidance: dict[str, Any] = {
        "char_card_rules": "",
        "merge_summary_rules": "",
        "recent_fixed_inject_count": 50,
    }
    ccp = profile_settings.get("charCardPrompt")
    if isinstance(ccp, list):
        for seg in ccp:
            if isinstance(seg, dict) and (seg.get("mainSlot") == "A" or seg.get("isMain")):
                text = str(seg.get("content", "")).strip()
                if text:
                    # Extract key rules & tone calibration without redundant <tableEdit> syntax boilerplate
                    guidance["char_card_rules"] = text
                break
    msp = profile_settings.get("mergeSummaryPrompt")
    if isinstance(msp, str) and msp.strip():
        guidance["merge_summary_rules"] = msp.strip()[:1200]
    return guidance


def load_shujuku_preset(
    *,
    paths: dict[str, Path],
    messages: list[dict[str, Any]],
    preset_override: str | None = None,
) -> dict[str, Any]:
    """
    Resolve active shujuku table template + prompt guidance + global injection config.
    Priority:
      1. Explicit --preset (file path or named preset in shujuku_v120_templatePresets_v1)
      2. Chat-level floor-0 TavernDB_ACU_InternalSheetGuide override
      3. Saved user shujuku profile template in settings.json
      4. Built-in independently written 4-sheet fallback template (build_original_default_template)
    """
    ns = _load_shujuku_storage_dict(paths["settings_file"])
    global_meta = _parse_maybe_double_json(ns.get(f"{SHUJUKU_PREFIX}_globalMeta_v1")) or {}
    if not isinstance(global_meta, dict):
        global_meta = {}
    iso_code = str(global_meta.get("activeIsolationCode") or "").strip()
    slot = urllib.parse.quote(iso_code, safe="") if iso_code else "__default__"

    profile_settings = _parse_maybe_double_json(ns.get(f"{SHUJUKU_PREFIX}_profile_v1__{slot}__settings")) or {}
    if not isinstance(profile_settings, dict):
        profile_settings = {}
    guidance = _extract_prompt_guidance(profile_settings)
    vec_cfg = global_meta.get("vectorMemoryConfigGlobal")
    if isinstance(vec_cfg, dict) and isinstance(vec_cfg.get("recentFixedInjectCount"), int):
        guidance["recent_fixed_inject_count"] = max(0, int(vec_cfg["recentFixedInjectCount"]))

    template_obj: dict[str, Any] | None = None
    template_source = ""
    preset_name = str(profile_settings.get("currentTemplatePresetName") or "").strip()

    # 1. Explicit preset override
    if preset_override:
        p = Path(preset_override)
        if p.is_file():
            loaded = _parse_maybe_double_json(p.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and any(k.startswith("sheet_") for k in loaded):
                template_obj = loaded
                template_source = f"preset_file:{p}"
                preset_name = p.stem
            elif isinstance(loaded, dict) and "templateStr" in loaded:
                inner = _parse_maybe_double_json(loaded["templateStr"])
                if isinstance(inner, dict):
                    template_obj = inner
                    template_source = f"preset_file:{p}"
                    preset_name = str(loaded.get("name") or p.stem)
            if template_obj is None:
                raise ValueError(f"Preset file does not contain valid shujuku sheet_* definitions: {p}")
        else:
            presets_store = _parse_maybe_double_json(ns.get(f"{SHUJUKU_PREFIX}_templatePresets_v1")) or {}
            if isinstance(presets_store, dict) and preset_override in presets_store:
                entry = presets_store[preset_override]
                raw_tpl = entry.get("templateStr") if isinstance(entry, dict) else entry
                parsed = _parse_maybe_double_json(raw_tpl)
                if isinstance(parsed, dict):
                    template_obj = parsed
                    template_source = f"named_preset:{preset_override}"
                    preset_name = preset_override
            if template_obj is None:
                avail = sorted(presets_store.keys()) if isinstance(presets_store, dict) else []
                raise ValueError(f"Shujuku template preset '{preset_override}' not found. Available named presets: {avail}")

    # 2. Chat-level override (floor 0 TavernDB_ACU_InternalSheetGuide)
    if template_obj is None and messages:
        guide = messages[0].get("TavernDB_ACU_InternalSheetGuide")
        if isinstance(guide, dict):
            tags = guide.get("tags")
            if isinstance(tags, dict):
                tag_entry = tags.get(iso_code) or tags.get("")
                if isinstance(tag_entry, dict) and isinstance(tag_entry.get("data"), dict):
                    candidate = tag_entry["data"]
                    if any(k.startswith("sheet_") for k in candidate):
                        template_obj = candidate
                        template_source = "chat_override"

    # 3. User saved shujuku profile template
    if template_obj is None:
        raw_profile_tpl = ns.get(f"{SHUJUKU_PREFIX}_profile_v1__{slot}__template")
        if raw_profile_tpl:
            parsed = _parse_maybe_double_json(raw_profile_tpl)
            if isinstance(parsed, dict) and any(k.startswith("sheet_") for k in parsed):
                template_obj = parsed
                template_source = f"shujuku_profile:{slot}"

    # 4. Built-in original Obsidian Archive default template (standalone, zero external dependency)
    if template_obj is None:
        template_obj = build_original_default_template()
        template_source = "obsidian_archive_builtin_default"
        if not preset_name:
            preset_name = "obsidian-archive-default"

    mate = template_obj.get("mate") if isinstance(template_obj.get("mate"), dict) else {}
    global_inj = mate.get("globalInjectionConfig") if isinstance(mate.get("globalInjectionConfig"), dict) else {}
    wrapper_placement = global_inj.get("wrapperPlacement") or {"position": "before_char", "depth": 2, "order": 99980}
    readable_placement = global_inj.get("readableEntryPlacement") or {"position": "before_char", "depth": 2, "order": 99981}

    sheets: list[dict[str, Any]] = []
    raw_sheets = [(k, v) for k, v in template_obj.items() if k != "mate" and isinstance(v, dict)]
    raw_sheets.sort(key=lambda kv: (kv[1].get("orderNo") if isinstance(kv[1].get("orderNo"), (int, float)) else 9999, kv[0]))

    for uid, sheet in raw_sheets:
        export_cfg = sheet.get("exportConfig") if isinstance(sheet.get("exportConfig"), dict) else {}
        if export_cfg.get("injectIntoWorldbook") is False:
            continue
        content_rows = sheet.get("content")
        header_row = content_rows[0] if isinstance(content_rows, list) and content_rows and isinstance(content_rows[0], list) else []
        columns = [str(c) for c in header_row if str(c) != "row_id"]
        if not columns:
            continue
        source_data = sheet.get("sourceData") if isinstance(sheet.get("sourceData"), dict) else {}
        sheets.append(
            {
                "uid": uid,
                "name": str(sheet.get("name") or uid),
                "orderNo": sheet.get("orderNo", 0),
                "columns": columns,
                "note": str(source_data.get("note") or ""),
                "initNode": str(source_data.get("initNode") or ""),
                "insertNode": str(source_data.get("insertNode") or ""),
                "updateNode": str(source_data.get("updateNode") or ""),
                "deleteNode": str(source_data.get("deleteNode") or ""),
                "exportConfig": {
                    "enabled": bool(export_cfg.get("enabled", False)),
                    "splitByRow": bool(export_cfg.get("splitByRow", False)),
                    "entryName": str(export_cfg.get("entryName") or sheet.get("name") or uid),
                    "entryType": str(export_cfg.get("entryType") or "constant"),
                    "keywords": str(export_cfg.get("keywords") or ""),
                    "preventRecursion": bool(export_cfg.get("preventRecursion", True)),
                    "injectionTemplate": str(export_cfg.get("injectionTemplate") or ""),
                    "extraIndexEnabled": bool(export_cfg.get("extraIndexEnabled", False)),
                    "extraIndexEntryName": str(export_cfg.get("extraIndexEntryName") or f"{sheet.get('name', uid)}-索引"),
                    "extraIndexColumns": list(export_cfg.get("extraIndexColumns") or []),
                    "extraIndexColumnModes": dict(export_cfg.get("extraIndexColumnModes") or {}),
                    "extraIndexInjectionTemplate": str(export_cfg.get("extraIndexInjectionTemplate") or ""),
                    "entryPlacement": dict(export_cfg.get("entryPlacement") or {"position": "at_depth_as_system", "depth": 2, "order": 10000}),
                    "extraIndexPlacement": dict(export_cfg.get("extraIndexPlacement") or {"position": "at_depth_as_system", "depth": 2, "order": 10010}),
                },
            }
        )

    return {
        "template_source": template_source,
        "preset_name": preset_name,
        "isolation_code": iso_code,
        "global_injection_config": {
            "wrapperPlacement": wrapper_placement,
            "readableEntryPlacement": readable_placement,
        },
        "prompt_guidance": guidance,
        "sheets": sheets,
    }


# ---------------------------------------------------------------------------
# Existing TavernDB-ACU Worldbook Parsing (Zero-Loss Continuation)
# ---------------------------------------------------------------------------


def _parse_markdown_table_rows(text: str) -> tuple[list[str], list[dict[str, str]]]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    headers: list[str] = []
    rows: list[dict[str, str]] = []
    i = 0
    while i < len(lines):
        if lines[i].startswith("|") and lines[i].endswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|$", lines[i + 1]):
            headers = [c.strip() for c in lines[i].strip("|").split("|")]
            i += 2
            while i < len(lines) and lines[i].startswith("|") and lines[i].endswith("|"):
                vals = [c.strip() for c in lines[i].strip("|").split("|")]
                row = {}
                for idx, h in enumerate(headers):
                    row[h] = vals[idx] if idx < len(vals) else ""
                rows.append(row)
                i += 1
            break
        i += 1
    return headers, rows


def parse_existing_sheets_from_book(book_data: dict[str, Any] | None, preset: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """
    Load existing sheet rows either from TavernDB-ACU-AgyMeta (exact JSON)
    or by parsing native shujuku TavernDB-ACU-* entries (for seamless continuation of shujuku chats).
    """
    if not book_data:
        return {}

    meta = extract_agy_meta_from_book(book_data)
    if meta and isinstance(meta.get("sheets"), dict):
        return {str(k): list(v) for k, v in meta["sheets"].items() if isinstance(v, list)}

    entries = list(book_data.get("entries", {}).values())
    parsed: dict[str, list[dict[str, Any]]] = {}

    # 1. Parse TavernDB-ACU-ReadableDataTable
    for e in entries:
        if isinstance(e, dict) and str(e.get("comment", "")).strip() == "TavernDB-ACU-ReadableDataTable":
            content = str(e.get("content", ""))
            sections = re.split(r"(?m)^#\s+", content)
            for sec in sections:
                sec = sec.strip()
                if not sec:
                    continue
                first_nl = sec.find("\n")
                if first_nl < 0:
                    continue
                sec_name = sec[:first_nl].strip()
                _, rows = _parse_markdown_table_rows(sec[first_nl + 1 :])
                if rows:
                    parsed[sec_name] = rows

    # 2. Parse TavernDB-ACU-CustomExport-* for each custom-export sheet in preset
    by_comment = {str(e.get("comment", "")).strip(): e for e in entries if isinstance(e, dict)}
    for sheet in preset["sheets"]:
        ec = sheet["exportConfig"]
        if not ec["enabled"]:
            continue
        entry_name = ec["entryName"]
        sheet_name = sheet["name"]
        if ec["splitByRow"]:
            header_entry = (
                by_comment.get(f"TavernDB-ACU-CustomExport-{entry_name}-表头")
                or by_comment.get(f"TavernDB-ACU-CustomExport-{entry_name}-包裹-上")
            )
            headers: list[str] = []
            if header_entry:
                headers, _ = _parse_markdown_table_rows(str(header_entry.get("content", "")))
            if not headers:
                modes = ec.get("extraIndexColumnModes") or {}
                headers = [c for c in sheet["columns"] if modes.get(c) != "index_only"]

            row_entries: list[tuple[int, dict[str, Any]]] = []
            pat = re.compile(rf"^TavernDB-ACU-CustomExport-{re.escape(entry_name)}-(\d+)$")
            for comment, e in by_comment.items():
                m = pat.match(comment)
                if m:
                    row_entries.append((int(m.group(1)), e))
            row_entries.sort(key=lambda x: x[0])

            # Optional extraIndex lookup to restore index_only columns (e.g. 一句话介绍)
            index_lookup: dict[str, dict[str, str]] = {}
            join_col = ""
            if ec["extraIndexEnabled"]:
                idx_entry = by_comment.get(f"TavernDB-ACU-CustomExport-{ec['extraIndexEntryName']}")
                if idx_entry:
                    idx_headers, idx_rows = _parse_markdown_table_rows(str(idx_entry.get("content", "")))
                    if idx_headers:
                        join_col = idx_headers[0]
                        for ir in idx_rows:
                            jk = ir.get(join_col, "").strip()
                            if jk:
                                index_lookup[jk] = ir

            sheet_rows: list[dict[str, Any]] = []
            for _, re_entry in row_entries:
                line = str(re_entry.get("content", "")).strip()
                for ln in line.splitlines():
                    ln = ln.strip()
                    if ln.startswith("|") and ln.endswith("|"):
                        vals = [c.strip() for c in ln.strip("|").split("|")]
                        row: dict[str, Any] = {}
                        for idx, h in enumerate(headers):
                            row[h] = vals[idx] if idx < len(vals) else ""
                        if join_col and row.get(join_col) in index_lookup:
                            for k2, v2 in index_lookup[row[join_col]].items():
                                if k2 not in row or not row[k2]:
                                    row[k2] = v2
                        # Recover any extra aliases stored in entry.key beyond the primary key column value
                        kw_cols = [c.strip() for c in re.split(r"[,，]", ec["keywords"]) if c.strip()]
                        primary_vals = {str(row.get(c, "")).strip() for c in kw_cols if row.get(c)}
                        extra_keys = [str(k).strip() for k in (re_entry.get("key") or []) if str(k).strip() and str(k).strip() not in primary_vals]
                        if extra_keys:
                            row["_aliases"] = extra_keys
                        sheet_rows.append(row)
                        break
            if sheet_rows:
                parsed[sheet_name] = sheet_rows
        else:
            whole_entry = by_comment.get(f"TavernDB-ACU-CustomExport-{entry_name}")
            if whole_entry:
                _, rows = _parse_markdown_table_rows(str(whole_entry.get("content", "")))
                if rows:
                    parsed[sheet_name] = rows

    return parsed


# ---------------------------------------------------------------------------
# Target Worldbook Resolution (RUBY [charBook, chatBook] Native Compatibility)
# ---------------------------------------------------------------------------


def find_existing_agy_book_for_chat(worlds_dir: Path, char_folder: str, chat_stem: str) -> tuple[str | None, dict[str, Any] | None, dict[str, Any] | None]:
    if not worlds_dir.is_dir():
        return None, None, None
    for book_file in sorted(worlds_dir.glob(f"{AGY_BOOK_PREFIX}*.json")):
        try:
            data = read_worldbook(book_file)
            meta = extract_agy_meta_from_book(data)
            if meta and meta.get("chat_stem") == chat_stem and meta.get("char_folder") == char_folder:
                return book_file.stem, data, meta
        except Exception:
            continue
    return None, None, None


def choose_new_agy_book_name(worlds_dir: Path, char_folder: str, chat_stem: str) -> str:
    existing_name, _, _ = find_existing_agy_book_for_chat(worlds_dir, char_folder, chat_stem)
    if existing_name:
        return existing_name

    base_name = f"{AGY_BOOK_PREFIX}{sanitize_filename_part(char_folder)}"
    base_path = worlds_dir / f"{base_name}.json"
    if not base_path.exists():
        return base_name

    existing_data = read_worldbook(base_path)
    meta = extract_agy_meta_from_book(existing_data)
    if meta and meta.get("chat_stem") == chat_stem and meta.get("char_folder") == char_folder:
        return base_name

    date_match = re.search(r"(\d{4}-\d{2}-\d{2})", chat_stem)
    suffix = date_match.group(1) if date_match else str(abs(hash(chat_stem)) % 100000)
    candidate = f"{base_name}-{suffix}"
    counter = 2
    while (worlds_dir / f"{candidate}.json").exists():
        candidate_data = read_worldbook(worlds_dir / f"{candidate}.json")
        candidate_meta = extract_agy_meta_from_book(candidate_data)
        if candidate_meta and candidate_meta.get("chat_stem") == chat_stem:
            return candidate
        candidate = f"{base_name}-{suffix}-{counter}"
        counter += 1
    return candidate


def resolve_target_worldbook(
    *,
    worlds_dir: Path,
    header: dict[str, Any],
    char_folder: str,
    chat_stem: str,
    override: str | None = None,
) -> dict[str, Any]:
    """
    Resolve which worldbook receives TavernDB-ACU-* entries so BOTH SillyTavern AND RUBY
    (which scans [charBook, chatBook]) read them natively with zero duplication:
      1. --target-book override
      2. If chat_metadata.world_info is set:
         - If charBook already has TavernDB-ACU-* entries and chatBook does not -> reuse charBook
           (avoids duplicate TavernDB-ACU-* entries across [charBook, chatBook])
         - Else -> write non-destructively into chatBook (e.g. ruby-<char>·剧情分析·<chatId>)
      3. If chat_metadata.world_info is unset:
         - If charBook already has TavernDB-ACU-* entries -> reuse charBook
         - Else -> create & bind dedicated chat book AGY记忆-<char> to chat_metadata.world_info
    """
    chat_meta = header.get("chat_metadata") if isinstance(header.get("chat_metadata"), dict) else {}
    chat_book = str(chat_meta.get("world_info") or "").strip() or None
    char_book_path = worlds_dir / f"{char_folder}.json"
    char_book = char_folder if char_book_path.is_file() else None
    char_book_data = read_worldbook(char_book_path) if char_book else None
    chat_book_data = read_worldbook(worlds_dir / f"{chat_book}.json") if chat_book else None

    if override:
        name = sanitize_filename_part(override)
        if not chat_book or chat_book == name:
            bind_mode = "chat_bound"
        elif char_book == name:
            bind_mode = "existing_char_book"
        else:
            bind_mode = "char_aux"
        return {
            "target_book": name,
            "bind_mode": bind_mode,
            "existing_chat_book": chat_book,
            "existing_char_book": char_book,
        }

    if chat_book:
        if char_book and char_book != chat_book and book_has_acu_entries(char_book_data) and not book_has_acu_entries(chat_book_data):
            return {
                "target_book": char_book,
                "bind_mode": "existing_char_book",
                "existing_chat_book": chat_book,
                "existing_char_book": char_book,
            }
        return {
            "target_book": chat_book,
            "bind_mode": "existing_chat_book",
            "existing_chat_book": chat_book,
            "existing_char_book": char_book,
        }

    if char_book and book_has_acu_entries(char_book_data):
        return {
            "target_book": char_book,
            "bind_mode": "existing_char_book",
            "existing_chat_book": None,
            "existing_char_book": char_book,
        }

    book_name = choose_new_agy_book_name(worlds_dir, char_folder, chat_stem)
    return {
        "target_book": book_name,
        "bind_mode": "chat_bound",
        "existing_chat_book": None,
        "existing_char_book": char_book,
    }


def resolve_chat_path(chats_dir: Path, query: str | None) -> Path:
    if not chats_dir.is_dir():
        raise FileNotFoundError(f"SillyTavern chats directory not found: {chats_dir}")

    all_chats = sorted(chats_dir.glob("*/*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not all_chats:
        raise FileNotFoundError(f"No .jsonl chat files found under {chats_dir}")

    if not query:
        return all_chats[0]

    candidate = Path(query)
    if candidate.is_file():
        return candidate

    rel_candidate = chats_dir / query
    if rel_candidate.is_file():
        return rel_candidate

    q_lower = query.lower()
    exact_folder = [p for p in all_chats if p.parent.name.lower() == q_lower]
    if exact_folder:
        return exact_folder[0]

    partial = [p for p in all_chats if q_lower in p.parent.name.lower() or q_lower in p.stem.lower()]
    if partial:
        return partial[0]

    raise FileNotFoundError(f"No chat matched query '{query}' under {chats_dir}")


# ---------------------------------------------------------------------------
# SillyTavern World Info Entry Builder & Shujuku Renderer
# ---------------------------------------------------------------------------


def _map_shujuku_placement(placement: dict[str, Any], default_pos: int = 4, default_depth: int = 4, default_order: int = 10000) -> tuple[int, int, int, int]:
    """Map placement config fields to SillyTavern World Info (position, depth, order, role)."""
    raw_pos = str(placement.get("position", "")).strip().lower()
    if raw_pos in ("before_char", "before_character", "before_character_definition", "0"):
        pos = 0
        depth = 4
        role = 0
    elif raw_pos in ("after_char", "after_character", "after_character_definition", "1"):
        pos = 1
        depth = 4
        role = 0
    elif raw_pos in ("at_depth_as_system", "system", "4"):
        pos = 4
        depth = int(placement.get("depth", default_depth)) if str(placement.get("depth", "")).lstrip("-").isdigit() else default_depth
        role = 0
    else:
        pos = default_pos
        depth = int(placement.get("depth", default_depth)) if str(placement.get("depth", "")).lstrip("-").isdigit() else default_depth
        role = 0

    order_raw = placement.get("order", default_order)
    order = int(order_raw) if isinstance(order_raw, (int, float)) else default_order
    return pos, depth, order, role


def build_st_entry(
    *,
    uid: int,
    display_index: int,
    comment: str,
    content: str,
    constant: bool,
    keys: list[str],
    position: int,
    depth: int,
    order: int,
    role: int = 0,
    disable: bool = False,
    selective: bool = True,
    prevent_recursion: bool = True,
    exclude_recursion: bool = False,
) -> dict[str, Any]:
    return {
        "uid": uid,
        "key": keys,
        "keysecondary": [],
        "comment": comment,
        "content": content,
        "constant": constant,
        "vectorized": False,
        "selective": selective,
        "selectiveLogic": 0,
        "addMemo": True,
        "order": order,
        "position": position,
        "disable": disable,
        "ignoreBudget": False,
        "excludeRecursion": exclude_recursion,
        "preventRecursion": prevent_recursion,
        "matchPersonaDescription": False,
        "matchCharacterDescription": False,
        "matchCharacterPersonality": False,
        "matchCharacterDepthPrompt": False,
        "matchScenario": False,
        "matchCreatorNotes": False,
        "delayUntilRecursion": False,
        "probability": 100,
        "useProbability": True,
        "depth": depth,
        "outletName": "",
        "group": "",
        "groupOverride": False,
        "groupWeight": 100,
        "scanDepth": None,
        "caseSensitive": None,
        "matchWholeWords": None,
        "useGroupScoring": False,
        "automationId": "",
        "role": role,
        "sticky": 0,
        "cooldown": 0,
        "delay": 0,
        "triggers": [],
        "displayIndex": display_index,
        "extensions": {
            "position": position,
            "exclude_recursion": exclude_recursion,
            "display_index": display_index,
            "probability": 100,
            "useProbability": True,
            "depth": depth,
            "selectiveLogic": 0,
            "outlet_name": "",
            "group": "",
            "group_override": False,
            "group_weight": 100,
            "prevent_recursion": prevent_recursion,
            "delay_until_recursion": False,
            "scan_depth": None,
            "match_whole_words": None,
            "use_group_scoring": False,
            "case_sensitive": None,
            "automation_id": "",
            "role": role,
            "vectorized": False,
            "sticky": 0,
            "cooldown": 0,
            "delay": 0,
            "match_persona_description": False,
            "match_character_description": False,
            "match_character_personality": False,
            "match_character_depth_prompt": False,
            "match_scenario": False,
            "match_creator_notes": False,
            "triggers": [],
            "ignore_budget": False,
        },
    }


def _escape_cell(val: Any) -> str:
    if val is None:
        return ""
    return str(val).replace("|", "｜").replace("\r\n", "\n").replace("\r", "\n").replace("\n", " ").strip()


def _render_md_table(columns: list[str], rows: list[dict[str, Any]]) -> str:
    lines = [
        "| " + " | ".join(columns) + " |",
        "|" + "|".join(["---"] * len(columns)) + "|",
    ]
    for r in rows:
        lines.append("| " + " | ".join(_escape_cell(r.get(c, "")) for c in columns) + " |")
    return "\n".join(lines)


def _is_managed_acu_comment(comment: str) -> bool:
    if comment.startswith(LEGACY_AGY_ENTRY_PREFIX):
        return True
    if not comment.startswith(ACU_ENTRY_PREFIX):
        return False
    # Never touch isolated or imported entries
    if comment.startswith("ACU-[") or comment.startswith("外部导入-"):
        return False
    return True


def render_shujuku_worldbook(
    *,
    existing_book: dict[str, Any] | None,
    preset: dict[str, Any],
    sheets_data: dict[str, list[dict[str, Any]]],
    meta: dict[str, Any],
) -> dict[str, Any]:
    """
    Render native shujuku TavernDB-ACU-* World Info entries while preserving every
    non-TavernDB-ACU-* entry (e.g. RUBY analysis entries, character lore) untouched.
    """
    preserved_entries: dict[str, dict[str, Any]] = {}
    used_uids: set[int] = set()
    if existing_book:
        for uid_str, entry in existing_book.get("entries", {}).items():
            if not isinstance(entry, dict):
                continue
            comment = str(entry.get("comment", "")).strip()
            if not _is_managed_acu_comment(comment):
                uid_int = int(entry.get("uid", uid_str))
                used_uids.add(uid_int)
                preserved_entries[str(uid_int)] = entry

    next_uid = (max(used_uids) + 1) if used_uids else 0

    def alloc_uid() -> int:
        nonlocal next_uid
        while next_uid in used_uids:
            next_uid += 1
        uid = next_uid
        used_uids.add(uid)
        next_uid += 1
        return uid

    generated: list[dict[str, Any]] = []

    def add_entry(**kwargs: Any) -> None:
        uid = alloc_uid()
        generated.append(build_st_entry(uid=uid, display_index=uid, **kwargs))

    # 1. Disabled TavernDB-ACU-AgyMeta checkpoint (ignored by ST and by RUBY reader.js:523)
    add_entry(
        comment=AGY_META_COMMENT,
        content=json.dumps(meta, ensure_ascii=False, indent=2),
        constant=False,
        selective=False,
        keys=[],
        position=4,
        depth=10000,
        order=99999,
        disable=True,
    )

    # 2. Separate standard sheets (into ReadableDataTable) vs custom-export sheets
    standard_sections: list[str] = []
    recent_fixed_count = int(preset.get("prompt_guidance", {}).get("recent_fixed_inject_count", 50))

    for sheet in preset["sheets"]:
        name = sheet["name"]
        cols = sheet["columns"]
        ec = sheet["exportConfig"]
        rows = sheets_data.get(name, [])

        if not ec["enabled"]:
            sec = f"# {name}\n\n{_render_md_table(cols, rows)}"
            standard_sections.append(sec)
            continue

        # Custom-export sheet (e.g. 重要角色表, 纪要表, 大总结)
        entry_name = ec["entryName"]
        modes = ec.get("extraIndexColumnModes") or {}
        main_cols = [c for c in cols if modes.get(c) != "index_only"]
        if not main_cols:
            main_cols = list(cols)

        pos, depth, base_order, role = _map_shujuku_placement(ec.get("entryPlacement") or {}, 4, 1000, 10000)
        prevent_rec = bool(ec.get("preventRecursion", True))
        kw_cols = [c.strip() for c in re.split(r"[,，]", ec.get("keywords", "")) if c.strip()]
        is_chronicle = (entry_name == "纪要") or (name == "纪要表")

        if ec["splitByRow"]:
            if rows:
                tpl = ec.get("injectionTemplate", "")
                table_header_md = f"# {name}\n\n| " + " | ".join(main_cols) + " |\n|" + "|".join(["---"] * len(main_cols)) + "|"
                if "$1" in tpl:
                    before_tpl, after_tpl = tpl.split("$1", 1)
                    before_text = f"{before_tpl.rstrip()}\n\n{table_header_md}" if before_tpl.strip() else table_header_md
                    add_entry(
                        comment=f"TavernDB-ACU-CustomExport-{entry_name}-包裹-上",
                        content=before_text,
                        constant=True,
                        selective=False,
                        keys=[],
                        position=pos,
                        depth=depth,
                        order=base_order + 1,
                        role=role,
                        prevent_recursion=prevent_rec,
                    )
                    row_order = base_order + 2
                else:
                    add_entry(
                        comment=f"TavernDB-ACU-CustomExport-{entry_name}-表头",
                        content=table_header_md,
                        constant=True,
                        selective=False,
                        keys=[],
                        position=pos,
                        depth=depth,
                        order=base_order - 1,
                        role=role,
                        prevent_recursion=prevent_rec,
                    )
                    row_order = base_order

                total_rows = len(rows)
                for idx, row in enumerate(rows, start=1):
                    row_keys: list[str] = []
                    for kc in kw_cols:
                        val = _escape_cell(row.get(kc, ""))
                        if val and val not in row_keys:
                            row_keys.append(val)
                    aliases = row.get("_aliases")
                    if isinstance(aliases, list):
                        for a in aliases:
                            a_clean = str(a).strip()
                            if a_clean and a_clean not in row_keys:
                                row_keys.append(a_clean)

                    # Match shujuku behavior: recent chronicle rows stay constant=True; older fall back to entryType
                    if is_chronicle and (total_rows - idx) < recent_fixed_count:
                        row_constant = True
                        row_selective = False
                    else:
                        row_constant = ec["entryType"] == "constant"
                        row_selective = not row_constant

                    row_line = "| " + " | ".join(_escape_cell(row.get(c, "")) for c in main_cols) + " |\n"
                    add_entry(
                        comment=f"TavernDB-ACU-CustomExport-{entry_name}-{idx}",
                        content=row_line,
                        constant=row_constant,
                        selective=row_selective,
                        keys=row_keys,
                        position=pos,
                        depth=depth,
                        order=row_order,
                        role=role,
                        prevent_recursion=prevent_rec,
                    )

                if "$1" in tpl:
                    _, after_tpl = tpl.split("$1", 1)
                    if after_tpl.strip():
                        add_entry(
                            comment=f"TavernDB-ACU-CustomExport-{entry_name}-包裹-下",
                            content=after_tpl.strip(),
                            constant=True,
                            selective=False,
                            keys=[],
                            position=pos,
                            depth=depth,
                            order=base_order + 3,
                            role=role,
                            prevent_recursion=prevent_rec,
                        )
        else:
            # Whole-table export (e.g. 大总结)
            if rows:
                table_md = f"# {name}\n\n{_render_md_table(main_cols, rows)}"
                tpl = ec.get("injectionTemplate", "")
                body = tpl.replace("$1", table_md) if "$1" in tpl else table_md
                whole_constant = ec["entryType"] == "constant"
                whole_keys: list[str] = []
                if not whole_constant:
                    for row in rows:
                        for kc in kw_cols:
                            v = _escape_cell(row.get(kc, ""))
                            if v and v not in whole_keys:
                                whole_keys.append(v)
                add_entry(
                    comment=f"TavernDB-ACU-CustomExport-{entry_name}",
                    content=body,
                    constant=whole_constant,
                    selective=not whole_constant,
                    keys=whole_keys,
                    position=pos,
                    depth=depth,
                    order=base_order,
                    role=role,
                    prevent_recursion=prevent_rec,
                )

        # Extra Index entry (e.g. 重要角色表-索引 / 纪要索引)
        if ec.get("extraIndexEnabled") and rows:
            idx_cols = [c for c in (ec.get("extraIndexColumns") or []) if c in cols]
            if idx_cols:
                idx_md = _render_md_table(idx_cols, rows)
                idx_tpl = ec.get("extraIndexInjectionTemplate", "")
                idx_body = idx_tpl.replace("$1", idx_md) if "$1" in idx_tpl else idx_md
                i_pos, i_depth, i_order, i_role = _map_shujuku_placement(ec.get("extraIndexPlacement") or {}, 4, 10000, 8010)
                add_entry(
                    comment=f"TavernDB-ACU-CustomExport-{ec['extraIndexEntryName']}",
                    content=idx_body,
                    constant=True,
                    selective=False,
                    keys=[],
                    position=i_pos,
                    depth=i_depth,
                    order=i_order,
                    role=i_role,
                    prevent_recursion=prevent_rec,
                )

    # 3. Emit ReadableDataTable + WrapperStart/WrapperEnd (ACU-compatible worldbook layout)
    if standard_sections:
        g_cfg = preset.get("global_injection_config") or {}
        w_pos, w_depth, w_order, w_role = _map_shujuku_placement(g_cfg.get("wrapperPlacement") or {}, 0, 4, 99980)
        r_pos, r_depth, r_order, r_role = _map_shujuku_placement(g_cfg.get("readableEntryPlacement") or {}, 0, 4, 99981)
        if r_order <= w_order:
            r_order = w_order + 1

        add_entry(
            comment="TavernDB-ACU-WrapperStart",
            content=(
                "<剧情档案快照>\n"
                "以下是基于本局聊天增量整理的最新结构化剧情档案；续写或分析剧情时请优先以此状态为准：\n\n"
            ),
            constant=True,
            selective=False,
            keys=["TavernDB-ACU-WrapperStart-Key"],
            position=w_pos,
            depth=w_depth,
            order=w_order,
            role=w_role,
            prevent_recursion=True,
        )
        add_entry(
            comment="TavernDB-ACU-ReadableDataTable",
            content="\n\n".join(standard_sections) + "\n\n",
            constant=True,
            selective=False,
            keys=["TavernDB-ACU-ReadableDataTable-Key"],
            position=r_pos,
            depth=r_depth,
            order=r_order,
            role=r_role,
            prevent_recursion=True,
        )
        add_entry(
            comment="TavernDB-ACU-WrapperEnd",
            content="</剧情档案快照>",
            constant=True,
            selective=False,
            keys=["TavernDB-ACU-WrapperEnd-Key"],
            position=w_pos,
            depth=w_depth,
            order=r_order + 1,
            role=w_role,
            prevent_recursion=True,
        )

    entries_dict: dict[str, dict[str, Any]] = dict(preserved_entries)
    for entry in generated:
        entries_dict[str(entry["uid"])] = entry
    return {"entries": entries_dict}


# ---------------------------------------------------------------------------
# Payload Validation & Sheet Merging
# ---------------------------------------------------------------------------


def _default_key_column(sheet: dict[str, Any]) -> str:
    ec = sheet["exportConfig"]
    kw = [c.strip() for c in re.split(r"[,，]", ec.get("keywords", "")) if c.strip()]
    if kw and kw[0] in sheet["columns"]:
        return kw[0]
    return sheet["columns"][0]


def validate_and_merge_sheets(
    *,
    preset: dict[str, Any],
    existing_sheets: dict[str, list[dict[str, Any]]],
    payload: Any,
    expected_script: str,
    allow_mixed_script: bool = False,
) -> tuple[int, dict[str, list[dict[str, Any]]]]:
    if not isinstance(payload, dict):
        raise ValueError("Payload root must be a JSON object")

    covered_to_floor = payload.get("covered_to_floor")
    if not isinstance(covered_to_floor, int) or isinstance(covered_to_floor, bool) or covered_to_floor < 0:
        raise ValueError("Payload requires non-negative integer 'covered_to_floor'")

    sheets_in = payload.get("sheets")
    if not isinstance(sheets_in, dict) or not sheets_in:
        raise ValueError("Payload requires non-empty object 'sheets' keyed by shujuku sheet name")

    sheet_by_name = {s["name"]: s for s in preset["sheets"]}
    unknown = [k for k in sheets_in.keys() if k not in sheet_by_name]
    if unknown:
        raise ValueError(f"Unknown sheet name(s) not in active shujuku preset: {unknown}. Allowed: {list(sheet_by_name.keys())}")

    if not allow_mixed_script:
        leaked = check_script_compliance(sheets_in, expected_script)
        if leaked:
            uniq = "".join(dict.fromkeys(leaked))[:30]
            raise ValueError(
                f"Script mismatch: chat is '{expected_script}', but payload contains {len(leaked)} "
                f"foreign-script character occurrence(s) (e.g. '{uniq}'). Rewrite all cell values in '{expected_script}' "
                f"(or pass --allow-mixed-script if intentional)."
            )

    merged: dict[str, list[dict[str, Any]]] = {k: list(v) for k, v in existing_sheets.items()}

    for s_name, spec in sheets_in.items():
        if not isinstance(spec, dict):
            raise ValueError(f"sheets['{s_name}'] must be an object with 'mode' and 'rows'")
        mode = str(spec.get("mode", "upsert")).strip().lower()
        if mode not in ("replace", "upsert", "append"):
            raise ValueError(f"sheets['{s_name}'].mode must be 'replace', 'upsert', or 'append', got {mode!r}")
        rows = spec.get("rows")
        if not isinstance(rows, list):
            raise ValueError(f"sheets['{s_name}'].rows must be a list")

        sheet_def = sheet_by_name[s_name]
        allowed_cols = set(sheet_def["columns"])
        cleaned_rows: list[dict[str, Any]] = []
        for idx, r in enumerate(rows):
            if not isinstance(r, dict):
                raise ValueError(f"sheets['{s_name}'].rows[{idx}] must be an object")
            clean_r: dict[str, Any] = {}
            for col in sheet_def["columns"]:
                if col in r and r[col] is not None:
                    clean_r[col] = str(r[col]).strip()
                else:
                    clean_r[col] = ""
            if "_aliases" in r and r["_aliases"] is not None:
                if not isinstance(r["_aliases"], list) or not all(isinstance(a, str) for a in r["_aliases"]):
                    raise ValueError(f"sheets['{s_name}'].rows[{idx}]._aliases must be a list of strings")
                clean_r["_aliases"] = [a.strip() for a in r["_aliases"] if a.strip()]
            # Warn-free strict check: forbid bogus column names
            extra_cols = [k for k in r.keys() if k not in allowed_cols and k != "_aliases"]
            if extra_cols:
                raise ValueError(f"sheets['{s_name}'].rows[{idx}] has unknown column(s): {extra_cols}. Allowed: {sheet_def['columns']}")
            cleaned_rows.append(clean_r)

        if mode == "replace":
            merged[s_name] = cleaned_rows
        elif mode == "append":
            merged[s_name] = merged.get(s_name, []) + cleaned_rows
        else:
            key_col = str(spec.get("key_column") or _default_key_column(sheet_def))
            if key_col not in allowed_cols:
                raise ValueError(f"sheets['{s_name}'].key_column '{key_col}' not in columns {sheet_def['columns']}")
            cur_list = list(merged.get(s_name, []))
            index_by_key: dict[str, int] = {}
            for i, existing_r in enumerate(cur_list):
                kv = str(existing_r.get(key_col, "")).strip()
                if kv:
                    index_by_key[kv] = i
            for incoming_r in cleaned_rows:
                kv = str(incoming_r.get(key_col, "")).strip()
                if kv and kv in index_by_key:
                    cur_list[index_by_key[kv]] = incoming_r
                else:
                    if kv:
                        index_by_key[kv] = len(cur_list)
                    cur_list.append(incoming_r)
            merged[s_name] = cur_list

    return covered_to_floor, merged


def next_chronicle_code(
    existing_sheets: dict[str, list[dict[str, Any]]],
    preset: dict[str, Any] | None = None,
) -> str:
    schema_names = [s.get("name", "") for s in (preset or {}).get("sheets_schema", [])]
    use_default_e = (
        "剧情编年史" in existing_sheets
        or ("剧情编年史" in schema_names and "纪要表" not in schema_names and "纪要" not in schema_names)
    )
    if use_default_e:
        max_num = 0
        for r in existing_sheets.get("剧情编年史", []):
            code = str(r.get("事件编号") or r.get("编码索引") or "").strip()
            m = re.match(r"^E(\d+)$", code)
            if m:
                max_num = max(max_num, int(m.group(1)))
        return f"E{max_num + 1:03d}"

    max_num = 0
    for name in ("纪要表", "纪要"):
        for r in existing_sheets.get(name, []):
            code = str(r.get("编码索引", "")).strip()
            m = re.match(r"^AM(\d+)$", code)
            if m:
                max_num = max(max_num, int(m.group(1)))
    return f"AM{max_num + 1:04d}"


# ---------------------------------------------------------------------------
# Backup, Chat Binding + Boundary Stamp, and Live Sync State
# ---------------------------------------------------------------------------


def backup_worldbook(book_path: Path, backups_dir: Path) -> Path | None:
    if not book_path.is_file():
        return None
    backups_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    bak_path = backups_dir / f"{book_path.stem}.{ts}.bak.json"
    shutil.copy2(book_path, bak_path)

    existing_baks = sorted(backups_dir.glob(f"{book_path.stem}.*.bak.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in existing_baks[MAX_BACKUPS_PER_BOOK:]:
        old.unlink(missing_ok=True)
    return bak_path


def update_chat_binding_and_boundary(
    *,
    chat_path: Path,
    settings_path: Path,
    char_folder: str,
    book_name: str,
    bind_mode: str,
    covered_to_floor: int,
) -> dict[str, Any]:
    """
    1. If bind_mode == 'chat_bound', bind chat_metadata.world_info = book_name.
       If bind_mode == 'char_aux', attach book_name to settings.json charLore.extraBooks.
       If bind_mode in ('existing_chat_book', 'existing_char_book'), preserve existing binding untouched.
    2. Stamp messages[covered_to_floor]['TavernDB_ACU_AgySync'] so RUBY's getShujukuBoundary()
       detects the summarized floor boundary natively.
    """
    raw_lines = [ln for ln in chat_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not raw_lines:
        raise ValueError(f"Cannot update empty chat file: {chat_path}")

    header = json.loads(raw_lines[0])
    messages = [json.loads(ln) for ln in raw_lines[1:]]
    if covered_to_floor < 0 or covered_to_floor >= len(messages):
        raise ValueError(f"covered_to_floor ({covered_to_floor}) out of range [0..{len(messages) - 1}]")

    chat_changed = False
    chat_meta = header.get("chat_metadata")
    if not isinstance(chat_meta, dict):
        chat_meta = {}
        header["chat_metadata"] = chat_meta

    if bind_mode == "chat_bound":
        if chat_meta.get("world_info") != book_name:
            chat_meta["world_info"] = book_name
            chat_changed = True
    elif bind_mode == "char_aux":
        if not settings_path.is_file():
            raise FileNotFoundError(f"SillyTavern settings.json not found for auxiliary binding: {settings_path}")
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
        wi_obj = settings.setdefault("world_info_settings", {}).setdefault("world_info", {})
        char_lore = wi_obj.setdefault("charLore", [])
        target_entry = next((it for it in char_lore if isinstance(it, dict) and it.get("name") == char_folder), None)
        if target_entry is None:
            char_lore.append({"name": char_folder, "extraBooks": [book_name]})
            atomic_write_json(settings_path, settings, indent=4)
        else:
            extra_books = target_entry.setdefault("extraBooks", [])
            if book_name not in extra_books:
                extra_books.append(book_name)
                atomic_write_json(settings_path, settings, indent=4)

    # Stamp RUBY-compatible TavernDB_ACU_* boundary marker on covered_to_floor
    boundary_payload = {
        "version": 2,
        "coveredToFloor": covered_to_floor,
        "targetBook": book_name,
        "updatedAt": utc_now_iso(),
    }
    messages[covered_to_floor][CHAT_BOUNDARY_KEY] = boundary_payload
    chat_changed = True

    if chat_changed:
        out_lines = [json.dumps(header, ensure_ascii=False)] + [json.dumps(m, ensure_ascii=False) for m in messages]
        atomic_write_text(chat_path, "\n".join(out_lines) + "\n")

    return {
        "mode": bind_mode,
        "chat_metadata_world_info": chat_meta.get("world_info"),
        "boundary_floor": covered_to_floor,
        "boundary_key": CHAT_BOUNDARY_KEY,
    }


def update_sync_state(
    *,
    sync_state_path: Path,
    book_name: str,
    char_folder: str,
    chat_stem: str,
    bind_mode: str,
    covered_to_floor: int,
) -> dict[str, Any]:
    if sync_state_path.is_file():
        state = json.loads(sync_state_path.read_text(encoding="utf-8"))
        if not isinstance(state, dict):
            state = {"version": 2, "books": {}}
    else:
        state = {"version": 2, "books": {}}

    books = state.setdefault("books", {})
    now_ms = utc_now_ms()
    books[book_name] = {
        "version": now_ms,
        "updatedAt": utc_now_iso(),
        "charFolder": char_folder,
        "chatStem": chat_stem,
        "bindMode": bind_mode,
        "coveredToFloor": covered_to_floor,
        "boundaryKey": CHAT_BOUNDARY_KEY,
    }
    state["version"] = 2
    state["updatedAt"] = now_ms
    atomic_write_json(sync_state_path, state, indent=2)
    return state


# ---------------------------------------------------------------------------
# CLI Commands
# ---------------------------------------------------------------------------


def cmd_list_chats(args: argparse.Namespace) -> int:
    paths = get_paths(Path(args.st_root), args.user_dir)
    chats_dir = paths["chats_dir"]
    worlds_dir = paths["worlds_dir"]
    if not chats_dir.is_dir():
        raise FileNotFoundError(f"SillyTavern chats directory not found: {chats_dir}")

    all_chats = sorted(chats_dir.glob("*/*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    rows: list[dict[str, Any]] = []
    for chat_path in all_chats[: args.limit]:
        header, messages = load_chat_jsonl(chat_path)
        char_folder = chat_path.parent.name
        chat_stem = chat_path.stem
        target_info = resolve_target_worldbook(
            worlds_dir=worlds_dir,
            header=header,
            char_folder=char_folder,
            chat_stem=chat_stem,
        )
        target_book = target_info["target_book"]
        book_data = read_worldbook(worlds_dir / f"{target_book}.json")
        agy_meta = extract_agy_meta_from_book(book_data)
        shujuku_boundary = get_shujuku_boundary_from_messages(messages)
        if agy_meta and isinstance(agy_meta.get("covered_to_floor"), int):
            covered_to = max(agy_meta["covered_to_floor"], shujuku_boundary)
        else:
            covered_to = shujuku_boundary

        total_floors = len(messages)
        unsummarized = max(0, total_floors - (covered_to + 1)) if covered_to >= 0 else total_floors
        rows.append(
            {
                "char_folder": char_folder,
                "chat_stem": chat_stem,
                "chat_path": str(chat_path),
                "mtime": datetime.datetime.fromtimestamp(chat_path.stat().st_mtime, datetime.timezone.utc).replace(microsecond=0).isoformat(),
                "total_floors": total_floors,
                "covered_to_floor": covered_to,
                "unsummarized_floors": unsummarized,
                "target_book": target_book,
                "bind_mode": target_info["bind_mode"],
                "existing_chat_book": target_info["existing_chat_book"],
                "has_acu_entries": book_has_acu_entries(book_data),
            }
        )

    print(json.dumps({"chats": rows}, ensure_ascii=False, indent=2))
    return 0


def cmd_inspect_chat(args: argparse.Namespace) -> int:
    paths = get_paths(Path(args.st_root), args.user_dir)
    chat_path = resolve_chat_path(paths["chats_dir"], args.chat)
    header, messages = load_chat_jsonl(chat_path)
    char_folder = chat_path.parent.name
    chat_stem = chat_path.stem

    preset = load_shujuku_preset(paths=paths, messages=messages, preset_override=args.preset)
    target_info = resolve_target_worldbook(
        worlds_dir=paths["worlds_dir"],
        header=header,
        char_folder=char_folder,
        chat_stem=chat_stem,
        override=args.target_book,
    )
    target_book = target_info["target_book"]
    book_data = read_worldbook(paths["worlds_dir"] / f"{target_book}.json")
    agy_meta = extract_agy_meta_from_book(book_data)
    existing_sheets = parse_existing_sheets_from_book(book_data, preset)

    shujuku_boundary = get_shujuku_boundary_from_messages(messages)
    if agy_meta and isinstance(agy_meta.get("covered_to_floor"), int):
        prev_covered = max(agy_meta["covered_to_floor"], shujuku_boundary)
    else:
        prev_covered = shujuku_boundary

    total_floors = len(messages)
    start_floor = args.from_floor if args.from_floor is not None else (0 if prev_covered < 0 else prev_covered + 1)
    if start_floor < 0:
        raise ValueError(f"--from-floor must be >= 0, got {start_floor}")
    end_floor = args.to_floor if args.to_floor is not None else (total_floors - 1)
    if end_floor >= total_floors:
        end_floor = total_floors - 1

    floors_out: list[dict[str, Any]] = []
    cleaned_texts_for_script: list[str] = []
    total_chars = 0
    truncated = False

    if start_floor <= end_floor and total_floors > 0:
        for idx in range(start_floor, end_floor + 1):
            msg = messages[idx]
            cleaned = clean_message_text(str(msg.get("mes", "")))
            cleaned_texts_for_script.append(cleaned)
            if args.max_chars and total_chars + len(cleaned) > args.max_chars and floors_out:
                truncated = True
                break
            total_chars += len(cleaned)
            floors_out.append(
                {
                    "floor": idx,
                    "role": "user" if msg.get("is_user") else "assistant",
                    "name": msg.get("name", ""),
                    "send_date": msg.get("send_date", ""),
                    "text": cleaned,
                }
            )
    else:
        # Still sample recent messages to detect script accurately
        for msg in messages[-min(10, len(messages)) :]:
            cleaned_texts_for_script.append(clean_message_text(str(msg.get("mes", ""))))

    script_info = detect_script(cleaned_texts_for_script)

    # Compact sheet schema spec for the subagent
    schema_for_agent = [
        {
            "name": s["name"],
            "columns": s["columns"],
            "export_mode": (
                "custom_split_by_row"
                if (s["exportConfig"]["enabled"] and s["exportConfig"]["splitByRow"])
                else ("custom_whole" if s["exportConfig"]["enabled"] else "readable_data_table")
            ),
            "default_key_column": _default_key_column(s),
            "note": s["note"],
            "insertNode": s["insertNode"],
            "updateNode": s["updateNode"],
            "deleteNode": s["deleteNode"],
        }
        for s in preset["sheets"]
    ]

    result = {
        "chat_path": str(chat_path),
        "char_folder": char_folder,
        "chat_stem": chat_stem,
        "user_name": header.get("user_name", ""),
        "target_book": target_book,
        "bind_mode": target_info["bind_mode"],
        "existing_chat_book": target_info["existing_chat_book"],
        "existing_char_book": target_info["existing_char_book"],
        "total_floors": total_floors,
        "previous_covered_to_floor": prev_covered,
        "requested_range": [start_floor, end_floor] if start_floor <= end_floor else None,
        "returned_range": [floors_out[0]["floor"], floors_out[-1]["floor"]] if floors_out else None,
        "truncated_by_max_chars": truncated,
        "next_episode_code": next_chronicle_code(existing_sheets, preset=preset),
        "script": script_info,
        "shujuku_preset": {
            "template_source": preset["template_source"],
            "preset_name": preset["preset_name"],
            "char_card_rules": preset["prompt_guidance"]["char_card_rules"],
            "sheets_schema": schema_for_agent,
        },
        "existing_sheets": existing_sheets,
        "floors": floors_out,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_apply_summary(args: argparse.Namespace) -> int:
    paths = get_paths(Path(args.st_root), args.user_dir)
    chat_path = resolve_chat_path(paths["chats_dir"], args.chat)
    header, messages = load_chat_jsonl(chat_path)
    char_folder = chat_path.parent.name
    chat_stem = chat_path.stem

    preset = load_shujuku_preset(paths=paths, messages=messages, preset_override=args.preset)
    target_info = resolve_target_worldbook(
        worlds_dir=paths["worlds_dir"],
        header=header,
        char_folder=char_folder,
        chat_stem=chat_stem,
        override=args.target_book,
    )
    target_book = target_info["target_book"]
    bind_mode = target_info["bind_mode"]
    book_path = paths["worlds_dir"] / f"{target_book}.json"
    existing_book = read_worldbook(book_path)
    existing_sheets = parse_existing_sheets_from_book(existing_book, preset)

    payload_text = Path(args.payload).read_text(encoding="utf-8")
    payload = json.loads(payload_text)

    # Detect chat script from messages up to covered_to_floor (or sample)
    sample_texts = [clean_message_text(str(m.get("mes", ""))) for m in messages[: min(len(messages), 40)]]
    script_info = detect_script(sample_texts)

    covered_to_floor, merged_sheets = validate_and_merge_sheets(
        preset=preset,
        existing_sheets=existing_sheets,
        payload=payload,
        expected_script=script_info["detected_script"],
        allow_mixed_script=bool(args.allow_mixed_script),
    )

    if len(messages) == 0:
        raise ValueError("Cannot apply summary to a chat with 0 messages")
    if covered_to_floor >= len(messages):
        raise ValueError(f"covered_to_floor ({covered_to_floor}) exceeds max floor index ({len(messages) - 1})")

    prev_meta = extract_agy_meta_from_book(existing_book) or {}
    meta = {
        "schema_version": 2,
        "format": "shujuku_tavern_db_acu",
        "char_folder": char_folder,
        "chat_stem": chat_stem,
        "target_book": target_book,
        "template_source": preset["template_source"],
        "preset_name": preset["preset_name"],
        "detected_script": script_info["detected_script"],
        "covered_to_floor": covered_to_floor,
        "updated_at": utc_now_iso(),
        "created_at": prev_meta.get("created_at") or utc_now_iso(),
        "sheets": merged_sheets,
    }

    rendered = render_shujuku_worldbook(
        existing_book=existing_book,
        preset=preset,
        sheets_data=merged_sheets,
        meta=meta,
    )

    backup_path = backup_worldbook(book_path, paths["backups_dir"])
    atomic_write_json(book_path, rendered, indent=2)

    chat_update = update_chat_binding_and_boundary(
        chat_path=chat_path,
        settings_path=paths["settings_file"],
        char_folder=char_folder,
        book_name=target_book,
        bind_mode=bind_mode,
        covered_to_floor=covered_to_floor,
    )

    sync_state = None
    if not args.no_sync_state:
        sync_state = update_sync_state(
            sync_state_path=paths["sync_state_file"],
            book_name=target_book,
            char_folder=char_folder,
            chat_stem=chat_stem,
            bind_mode=bind_mode,
            covered_to_floor=covered_to_floor,
        )

    sheet_counts = {name: len(rows) for name, rows in merged_sheets.items()}
    summary_out = {
        "status": "ok",
        "book_name": target_book,
        "book_path": str(book_path),
        "backup_path": str(backup_path) if backup_path else None,
        "template_source": preset["template_source"],
        "detected_script": script_info["detected_script"],
        "covered_to_floor": covered_to_floor,
        "total_floors": len(messages),
        "total_entries": len(rendered["entries"]),
        "sheet_row_counts": sheet_counts,
        "binding_and_boundary": chat_update,
        "sync_state_updated": bool(sync_state),
    }
    print(json.dumps(summary_out, ensure_ascii=False, indent=2))
    return 0


def cmd_verify_book(args: argparse.Namespace) -> int:
    paths = get_paths(Path(args.st_root), args.user_dir)
    chat_path = resolve_chat_path(paths["chats_dir"], args.chat) if args.chat else None
    header: dict[str, Any] = {}
    messages: list[dict[str, Any]] = []
    if chat_path:
        header, messages = load_chat_jsonl(chat_path)

    if args.book:
        book_name = sanitize_filename_part(args.book)
    elif chat_path:
        target_info = resolve_target_worldbook(
            worlds_dir=paths["worlds_dir"],
            header=header,
            char_folder=chat_path.parent.name,
            chat_stem=chat_path.stem,
        )
        book_name = target_info["target_book"]
    else:
        raise ValueError("Provide either --book or --chat to verify-book")

    book_path = paths["worlds_dir"] / f"{book_name}.json"
    book_data = read_worldbook(book_path)
    if book_data is None:
        raise FileNotFoundError(f"Worldbook not found: {book_path}")

    entries = book_data["entries"]
    errors: list[str] = []
    acu_entries: list[str] = []
    preserved_entries: list[str] = []
    for k, entry in entries.items():
        if not isinstance(entry, dict):
            errors.append(f"entries[{k}] is not an object")
            continue
        if str(entry.get("uid")) != str(k):
            errors.append(f"entries[{k}].uid ({entry.get('uid')}) != key '{k}'")
        if not isinstance(entry.get("key"), list):
            errors.append(f"entries[{k}].key is not a list")
        comment = str(entry.get("comment", ""))
        if comment.startswith(ACU_ENTRY_PREFIX):
            acu_entries.append(comment)
        else:
            preserved_entries.append(comment)

    meta = extract_agy_meta_from_book(book_data)
    ruby_boundary = get_shujuku_boundary_from_messages(messages) if messages else None
    ruby_readable_count = sum(
        1
        for c in acu_entries
        if c == "TavernDB-ACU-ReadableDataTable"
        or (c.startswith("TavernDB-ACU-CustomExport-") and not c.endswith("-包裹-下"))
    )
    if ruby_readable_count == 0:
        errors.append("No RUBY-readable TavernDB-ACU entries found")
    if chat_path and (ruby_boundary is None or ruby_boundary < 0):
        errors.append("Chat has no TavernDB_ACU_* boundary marker; RUBY getShujukuBoundary() would return -1")

    report = {
        "valid": len(errors) == 0,
        "book_name": book_name,
        "book_path": str(book_path),
        "total_entries": len(entries),
        "acu_entry_count": len(acu_entries),
        "ruby_readable_entry_count": ruby_readable_count,
        "preserved_non_acu_entry_count": len(preserved_entries),
        "ruby_boundary_floor": ruby_boundary,
        "covered_to_floor": meta.get("covered_to_floor") if meta else None,
        "detected_script": meta.get("detected_script") if meta else None,
        "template_source": meta.get("template_source") if meta else None,
        "errors": errors,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="SillyTavern shujuku-compatible memory worldbook CLI (v2)")
    p.add_argument("--st-root", default=str(DEFAULT_ST_ROOT), help="SillyTavern root directory")
    p.add_argument("--user-dir", default=DEFAULT_USER_DIR, help="SillyTavern user directory name")

    sub = p.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list-chats", help="List recent SillyTavern chats and summary status")
    p_list.add_argument("--limit", type=int, default=15)
    p_list.set_defaults(func=cmd_list_chats)

    p_inspect = sub.add_parser("inspect-chat", help="Inspect shujuku preset, existing tables, script, and unsummarized floors")
    p_inspect.add_argument("--chat", default=None, help="Character folder name, partial chat name, or .jsonl path")
    p_inspect.add_argument("--preset", default=None, help="Optional shujuku preset name or JSON file path")
    p_inspect.add_argument("--target-book", default=None, help="Override target worldbook name")
    p_inspect.add_argument("--from-floor", type=int, default=None, help="Start floor index (0-based)")
    p_inspect.add_argument("--to-floor", type=int, default=None, help="End floor index (0-based, inclusive)")
    p_inspect.add_argument("--max-chars", type=int, default=90000, help="Soft char limit for returned floors")
    p_inspect.set_defaults(func=cmd_inspect_chat)

    p_apply = sub.add_parser("apply-summary", help="Write native TavernDB-ACU-* entries, stamp RUBY boundary, and update sync state")
    p_apply.add_argument("--chat", required=True, help="Character folder name, partial chat name, or .jsonl path")
    p_apply.add_argument("--payload", required=True, help="Path to JSON summary payload file")
    p_apply.add_argument("--preset", default=None, help="Optional shujuku preset name or JSON file path")
    p_apply.add_argument("--target-book", default=None, help="Override target worldbook name")
    p_apply.add_argument("--allow-mixed-script", action="store_true", help="Allow Traditional/Simplified script mismatch")
    p_apply.add_argument("--no-sync-state", action="store_true", help="Do not touch agy-memory-sync/sync-state.json")
    p_apply.set_defaults(func=cmd_apply_summary)

    p_verify = sub.add_parser("verify-book", help="Validate worldbook schema and RUBY compatibility")
    p_verify.add_argument("--book", default=None, help="Worldbook name (without .json)")
    p_verify.add_argument("--chat", default=None, help="Chat query to verify binding & RUBY boundary")
    p_verify.set_defaults(func=cmd_verify_book)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
