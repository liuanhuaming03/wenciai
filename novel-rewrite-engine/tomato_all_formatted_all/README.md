# tomato_all 格式统一处理报告

- 输入目录：`/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/tomato_all`
- 输出目录：`/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/tomato_all_formatted_all`
- 文件总数：`813`
- 阶段1清理伪头文件数：`813`
- 阶段2标准化章节头文件数：`675`
- 阶段2标准化章节头总数：`6935`
- 单章候选修正文件数：`29`
- 统计表异常标记文件数：`688`

## 输出结构

- `tomato_all/`：原始文件副本。
- `tomato_all_single_chapter_fixed/`：最终格式统一后的可用文本。

## 处理过程

1. 复制原始 `tomato_all`，作为未改动备份。
2. 在内存中删除每篇开头的伪统一章节壳，例如 `======================================== / 第1章 / ========================================`。
3. 在内存中识别独占一行的章节标记，例如 `1`、`01`、`1.`、`1、`、`** 1.`、`第一章`、`第1章`。
4. 将识别到的章节标记统一改成 `第01章`、`第02章` 这种格式。
5. 对统计中只有 1-3 个章头的疑似单章文本，保留第一个章头为 `第01章`，删除后续误识别章头。
6. 只写出最终文本，不保留中间态目录。

## 异常样例

- `10年转了150万老婆本，出车祸亲妈连5万押金都不肯交.txt`：chapter_count=10，flags=long_intro
- `200万嫁妆存定期，4s店突然来电，婆婆慌了.txt`：chapter_count=12，flags=long_intro
- `25一斤的排骨买不起，2500的核桃说买就买.txt`：chapter_count=8，flags=long_intro
- `60岁大妈起诉我顶替她的名字上大学，但40年前我还没出生啊.txt`：chapter_count=8，flags=long_intro
- `8年家庭群里没有我，离婚那天我在群里发了财产分割书.txt`：chapter_count=12，flags=long_intro
- `一个宿舍有两个省的室友，直到他们开始用方言交流了.txt`：chapter_count=11，flags=long_intro
- `一次体检，曝光我爸的双面人生.txt`：chapter_count=7，flags=long_intro
- `一箱分给小朋友的进口樱桃，暴露老婆第二个家.txt`：chapter_count=1，flags=long_intro
- `一觉醒来，十四亿人消失了.txt`：chapter_count=9，flags=long_intro;starts_not_1
- `七岁儿子年终总结嫌我败家，我拿出账单他们傻眼了.txt`：chapter_count=7，flags=long_intro;starts_not_1
- `七年不涨薪，我离职后店黄了.txt`：chapter_count=10，flags=long_intro
- `丈母娘被男管家逼吃虾饺过敏致死，老婆却说活该.txt`：chapter_count=9，flags=long_intro
- `三个兽夫嫌我娇气后，怎么后悔了呢.txt`：chapter_count=0，flags=no_headers
- `上一世妈妈不爱我，这一世变了.txt`：chapter_count=8，flags=long_intro
- `上门给雇主喂猫，却发现雇主家的情侣照里有我男朋友.txt`：chapter_count=6，flags=long_intro
- `不为谁开的花期.txt`：chapter_count=9，flags=long_intro
- `不再许你人间朝暮.txt`：chapter_count=8，flags=long_intro
- `不听话的魅魔，就该销毁.txt`：chapter_count=7，flags=long_intro;non_contiguous
- `不当恶毒男配后，我带雇主躺平人生.txt`：chapter_count=0，flags=no_headers
- `不捡.txt`：chapter_count=9，flags=long_intro
- `不知道1+1等于几，妈妈把我丢在高速公路上.txt`：chapter_count=8，flags=long_intro
- `不知道1加1等于几妈妈把我丢在高速公路上.txt`：chapter_count=8，flags=long_intro
- `与君长诀，岁岁不见.txt`：chapter_count=11，flags=long_intro
- `与岁同安，与时决晏.txt`：chapter_count=9，flags=long_intro
- `世子夫人她诡计多端.txt`：chapter_count=13，flags=long_intro
- `世子妃她横行霸道，杀伤力真的不要太强.txt`：chapter_count=10，flags=long_intro
- `两套房给弟疯姑姑给我，妈笑我蠢，岂料姑姑才是我的底牌.txt`：chapter_count=10，flags=long_intro
- `两百餐费变三千我反手报警经理吓瘫.txt`：chapter_count=12，flags=long_intro
- `丧偶3年没改嫁，嫂子年夜饭上突然叫我狐狸精.txt`：chapter_count=10，flags=long_intro
- `中了千万彩票后，整条小吃街都针对我涨价.txt`：chapter_count=9，flags=long_intro
