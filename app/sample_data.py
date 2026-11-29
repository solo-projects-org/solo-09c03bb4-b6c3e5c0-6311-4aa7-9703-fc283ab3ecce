# -*- coding: utf-8 -*-
"""内置样例：同一段节目的中文 / 英文定稿字幕，拆句方式不同。

样例刻意覆盖：
- 一对一对应
- 一对多 / 多对一（一行对多行）
- 交叉对应（8↔9, 9↔8）导致两个连通分量顺序反转，被迫合并为较粗的一段
- 待对齐行：左侧第 2、5 行在所有段之外；右侧第 5 行在所有段之外
  （右侧第 11 行虽未参与对应，但落在段 6 的 10–12 行覆盖范围内，按规则并入该段文本）
- 专名译法（多处源词共用译文行）：左侧第 3 行只直接对应右侧第 2 行，左侧第 4 行
  对应右侧第 2–4 行，两行的「街」共用右侧第 2 行这个译文行，靠右侧第 2–3 行
  两处 street 恰好配平并通过；左侧第 11 行两处「街」只直接对应右侧第 13 行里
  的一处 street，核查报告「所需 2 / 可用 1」；左侧第 8–9 行因交叉对应只能使用
  右侧第 8–9 行（无 street、无 signboard），报告「所需 2 / 可用 0」。
"""

SAMPLE_L1 = """大家好，欢迎收听本期城市夜谈。
（片头音乐）
今天我们聊聊老街的故事。
这条街有上百年历史，藏着几代人的回忆。
【旁白】
老茶馆早上五点就开门。
熟客们总坐同一个位置，点同一壶茶。
后来街道改造，老店铺陆续搬走。
如今只剩下那块旧招牌，还挂在原地。
感谢收听，我们下期再见。
老街的招牌还挂在街口。"""

SAMPLE_L2 = """Hi everyone, welcome to City Night Talk.
Tonight, stories of the old street.
This street is over a hundred years old.
It holds the memories of several generations.
(MUSIC STING)
The old teahouse opens at five in the morning.
The regulars keep the same seats and order the same tea.
Later came the urban renewal.
One by one, the old shops moved away.
Today only the old signboard remains, still hanging in place.
[END THEME]
Thanks for listening. See you next time.
The old signboard still hangs at the street corner."""

SAMPLE_PAIRS = """# 每行一对行号：左侧行号  右侧行号（支持逗号、制表符、冒号、箭头、空格分隔）
1, 1
3, 2
4, 2
4, 3
4, 4
6, 6
7, 7
8, 9
9, 8
10, 10
10, 12
11, 13"""

# 源词 → 固定译名。刻意覆盖：
# - 左侧第 3、4 行共用右侧第 2 行的对应关系，右侧第 3 行的第二处 street 参与配平；
# - 左侧第 11 行两处「街」只能使用右侧第 13 行的一处 street，演示「所需 2 / 可用 1」；
# - 左侧第 8、9 行交叉对应到没有 street / signboard 的译文行，演示「可用 0」。
SAMPLE_TERMS = [
    ("城市夜谈", "City Night Talk"),
    ("街", "street"),
    ("老茶馆", "The old teahouse"),
    ("同一", "the same"),
    ("招牌", "signboard"),
]


def sample_terms() -> list:
    return list(SAMPLE_TERMS)


def sample_payload() -> dict:
    return {
        "l1_text": SAMPLE_L1,
        "l2_text": SAMPLE_L2,
        "pairs_text": SAMPLE_PAIRS,
        "terms": SAMPLE_TERMS,
    }
