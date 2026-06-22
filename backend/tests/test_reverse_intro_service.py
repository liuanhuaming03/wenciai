from __future__ import annotations

import sys
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from services.reverse_intro import ReverseIntroService
from services.adapter.llm_extractor import LLMExtractor


SAMPLE_INTRO = """我的男友是真性情，说话从不过脑。
我问这件衣服穿好不好看。
他嗤笑。
"粉色娇嫩，如今你几岁了？"
兄弟问他为什么和老女人在一起，是不是被胁迫。
他搂着我笑得肆意。
"这还看不出来？因为有钱啊！"
直到后来人口普查上门登记，
警察问他为什么户口本，
他一个被我解救的黑户不敢说话，下意识望向我。
我终于以为他懂得该闭嘴时闭嘴。
下一秒，
他却笑得梨涡深陷。
"因为我是她的童养夫啊，我是被她拐卖来的。"
"""


def test_generate_plan_retries_with_compact_prompt_when_model_returns_invalid_json():
    calls: list[dict] = []
    outputs = iter(
        [
            "这里是框架说明，但不是 JSON，导致首次解析失败。",
            """
            {
              "tagged_setting": {
                "男主": {"value": "被女主解救的黑户", "source": "intro_explicit"}
              },
              "creative_fill_options": [],
              "chapter_contract_map": [
                {"chapter": 1, "contract_ids": ["fact_1"], "goal": "建立真性情误伤", "causal": "导语事实开场"},
                {"chapter": 10, "contract_ids": ["non_negotiable_1"], "goal": "人口普查爆点", "causal": "回收童养夫"}
              ],
              "chapter_outline": [
                {"chapter": 1, "plot": "女主在试衣间问粉色裙子好不好看，男主当面毒舌评价后又把外套递给她，女主拒绝接过。", "article_emotion": "尴尬、受伤。", "reader_emotion": "替女主憋屈，注意男主反向补偿。", "pace": "开场直接冲突。"},
                {"chapter": 2, "plot": "兄弟聚会追问男主恋爱原因，男主用有钱玩笑羞辱女主，女主当场抽走他的手离席。", "article_emotion": "难堪、愤怒。", "reader_emotion": "对男主生气，期待女主反击。", "pace": "公开场合升级。"},
                {"chapter": 3, "plot": "女主发现男主所有实名登记都绕开证件，男主抢走旧档案袋并用玩笑岔开追问。", "article_emotion": "怀疑、压迫。", "reader_emotion": "对身份异常产生好奇。", "pace": "证件线索埋伏。"},
                {"chapter": 4, "plot": "女主提出分开冷静，男主半夜修好她的门锁却没有解释，关系进入冷战。", "article_emotion": "失望、克制。", "reader_emotion": "希望男主付出解释代价。", "pace": "关系降温。"},
                {"chapter": 5, "plot": "社区通知预登记，男主第一次明显慌乱，兄弟说漏他小时候没有正式名字。", "article_emotion": "紧张、疑云。", "reader_emotion": "预感身份爆点接近。", "pace": "压力推进。"},
                {"chapter": 6, "plot": "女主逼问证件来源，男主承认曾被女主从黑工点带出，却避开户籍来历。", "article_emotion": "对峙、未解。", "reader_emotion": "理解部分动机但等待真相。", "pace": "半个真相。"},
                {"chapter": 7, "plot": "人口普查人员和民警上门，男主被问到户口本时下意识望向女主，女主以为他终于会闭嘴。", "article_emotion": "高压、屏息。", "reader_emotion": "紧张等待名场面兑现。", "pace": "高潮前停顿。"},
                {"chapter": 8, "plot": "男主笑着说自己是女主童养夫还被她拐卖，民警要求两人分开说明情况。", "article_emotion": "荒唐、危险。", "reader_emotion": "被爆点击中，担心现实后果。", "pace": "爆点兑现。"},
                {"chapter": 9, "plot": "分开询问中，女主拿出当年报警和救助记录，男主说清没有户口和害怕被丢下的原因。", "article_emotion": "真相、心酸。", "reader_emotion": "理解男主但仍要求他承担伤害。", "pace": "证据反证。"},
                {"chapter": 10, "plot": "身份补登记启动后，男主在兄弟和民警面前认真道歉，女主要求他以后该闭嘴时闭嘴、该说清时说清。", "article_emotion": "收束、克制。", "reader_emotion": "认可成长但接受不轻易和解。", "pace": "主题回收。"}
              ],
              "framework_text": "第1章：建立真性情误伤\\n第10章：人口普查爆点",
              "generation_brief": "严格兑现导语契约。",
              "validation_checklist": ["保留人口普查", "保留童养夫爆点"]
            }
            """,
        ]
    )

    def fake_chat(**kwargs):
        calls.append(kwargs)
        return next(outputs)

    service = ReverseIntroService(chat=fake_chat)
    result = service.generate_plan(
        intro_text=SAMPLE_INTRO,
        contract={"facts": ["男友说话从不过脑"], "non_negotiables": ["保留童养夫爆点"]},
        chapter_count=10,
    )

    assert len(calls) == 2
    assert "紧凑 JSON" in calls[1]["user_prompt"]
    assert result["chapter_count"] == 10
    assert "第10章" in result["framework_text"]


def test_generate_plan_injects_rag_references_and_consistency_contract():
    calls: list[dict] = []

    def fake_chat(**kwargs):
        calls.append(kwargs)
        return """
        {
          "tagged_setting": {
            "男主": {"value": "嘴笨但每次伤人后会补偿", "source": "intro_inferred"}
          },
          "creative_fill_options": [],
          "male_lead_consistency_contract": {
            "core_drive": "害怕被抛弃，所以用玩笑遮掩依赖",
            "behavior_rules": ["毒舌必须伴随后悔或补偿动作"],
            "transition_beats": ["第1章埋后悔微表情", "第3章解释黑户羞耻感"],
            "forbidden_breaks": ["不能从公开羞辱直接跳到无铺垫深情"]
          },
          "rag_reference_usage": [
            {"reference_id": "rag_1", "usage": "学习毒舌后补偿动作"}
          ],
          "chapter_contract_map": [
            {"chapter": 1, "contract_ids": ["fact_1"], "goal": "毒舌伤人但埋后悔种子", "causal": "动作补偿"},
            {"chapter": 6, "contract_ids": ["non_negotiable_1"], "goal": "人口普查爆点", "causal": "回收身份秘密"}
          ],
          "framework_text": "第1章：毒舌伤人但埋后悔种子\\n第6章：人口普查爆点",
          "generation_brief": "每次嘴毒都必须有补偿或逃避动作。",
          "validation_checklist": ["每章检查男主行为动机是否连续"]
        }
        """

    def fake_retrieve(*, intro_text: str, contract: dict, limit: int = 6):
        return [
            {
                "id": "rag_1",
                "title": "参考片段A",
                "route": "dialogue",
                "reason": "毒舌但补偿",
                "text": "男主嘴上刻薄，手却把伞偏向女主。",
            }
        ]

    service = ReverseIntroService(chat=fake_chat, reference_retriever=fake_retrieve)
    result = service.generate_plan(
        intro_text=SAMPLE_INTRO,
        contract={"facts": ["男友说话从不过脑"], "non_negotiables": ["保留童养夫爆点"]},
        chapter_count=6,
    )

    assert "RAG参考片段" in calls[0]["user_prompt"]
    assert "男主行为一致性契约" in calls[0]["user_prompt"]
    assert "男主嘴上刻薄，手却把伞偏向女主" in calls[0]["user_prompt"]
    assert result["rag_references"][0]["id"] == "rag_1"
    assert result["male_lead_consistency_contract"]["core_drive"] == "害怕被抛弃，所以用玩笑遮掩依赖"


def test_generate_plan_builds_standard_framework_from_chapter_outline():
    def fake_chat(**kwargs):
        return """
        {
          "tagged_setting": {},
          "creative_fill_options": [],
          "male_lead_consistency_contract": {},
          "rag_reference_usage": [],
          "chapter_contract_map": [],
          "chapter_outline": [
            {
              "chapter": 1,
              "plot": "女主试穿粉色衣服，男友嗤笑说她年纪不适合，女主当场收起期待。",
              "article_emotion": "尴尬、受伤、压抑。",
              "reader_emotion": "替女主憋屈，开始警惕男主的说话方式。",
              "pace": "开场直接进入羞辱场景，快速建立关系伤口。"
            },
            {
              "chapter": 2,
              "plot": "兄弟追问男主是否被胁迫，男主笑着说因为女主有钱，女主第一次明确反击。",
              "article_emotion": "难堪、愤怒、关系失衡。",
              "reader_emotion": "对男主生气，期待女主后续追问真相。",
              "pace": "公开场合升级冲突，用对话推动关系裂痕。"
            }
          ],
          "framework_text": "第一章：粗略摘要不能直接用于正文生成",
          "generation_brief": "",
          "validation_checklist": []
        }
        """

    service = ReverseIntroService(chat=fake_chat)
    result = service.generate_plan(
        intro_text=SAMPLE_INTRO,
        contract={"facts": ["男友说话从不过脑"], "non_negotiables": ["保留童养夫爆点"]},
        chapter_count=6,
    )

    assert "第1章：\n剧情：" in result["framework_text"]
    assert "文章情绪：" in result["framework_text"]
    assert "读者情绪：" in result["framework_text"]
    assert "本章节奏：" in result["framework_text"]
    assert "第一章：粗略摘要" not in result["framework_text"]


def test_generate_plan_normalizes_summary_lines_to_standard_framework():
    def fake_chat(**kwargs):
        return """
        {
          "tagged_setting": {},
          "creative_fill_options": [],
          "male_lead_consistency_contract": {},
          "rag_reference_usage": [],
          "chapter_contract_map": [],
          "framework_text": "第一章：展现男女主的相处模式以及男友说话不过脑的特点。男友对女主的问题嗤笑并说出毒舌的话，女主有相应的反应。\\n第二章：进一步刻画男友的性格以及女主的态度。男友在兄弟面前的回答引发了一些情况，女主的反应更加强烈。",
          "generation_brief": "",
          "validation_checklist": []
        }
        """

    service = ReverseIntroService(chat=fake_chat)
    result = service.generate_plan(
        intro_text=SAMPLE_INTRO,
        contract={"facts": ["男友说话从不过脑"], "non_negotiables": ["保留童养夫爆点"]},
        chapter_count=6,
    )

    assert result["framework_text"].startswith("第1章：\n剧情：展现男女主")
    assert "第2章：\n剧情：进一步刻画男友" in result["framework_text"]
    assert result["framework_text"].count("文章情绪：") == 2
    assert result["framework_text"].count("读者情绪：") == 2
    assert result["framework_text"].count("本章节奏：") == 2


def test_generate_plan_repairs_weak_framework_with_early_climax_and_vague_late_chapters():
    calls: list[dict] = []
    outputs = iter(
        [
            """
            {
              "tagged_setting": {},
              "creative_fill_options": [],
              "male_lead_consistency_contract": {
                "core_drive": "害怕被抛弃",
                "behavior_rules": ["说错话后补偿"]
              },
              "rag_reference_usage": [],
              "chapter_contract_map": [],
              "framework_text": "第1章：\\n剧情：女友询问衣服是否好看，男友毒舌评价。兄弟询问男友与女友在一起的原因，男友再次说出不当言论。\\n文章情绪：尴尬、气愤\\n读者情绪：对男友不满\\n本章节奏：适中\\n\\n第2章：\\n剧情：人口普查上门登记，警察询问男友户口本，男友说出童养夫和被拐卖的话语。\\n文章情绪：震惊、无奈\\n读者情绪：担忧\\n本章节奏：适中\\n\\n第3章：\\n剧情：女友回忆解救男友的过程，以及男友说话不过脑的一些过往经历。\\n文章情绪：回忆、感慨\\n读者情绪：好奇\\n本章节奏：较慢\\n\\n第4章：\\n剧情：男友意识到自己的行为对女友造成了伤害，内心开始挣扎，出现一些补偿动作或言语。\\n文章情绪：纠结、懊悔\\n读者情绪：欣慰\\n本章节奏：适中\\n\\n第5章：\\n剧情：女友对男友的补偿行为有所回应，两人的关系出现微妙变化。\\n文章情绪：复杂、期待\\n读者情绪：希望两人的关系能够改善\\n本章节奏：适中\\n\\n第6章：\\n剧情：警察对男友的说法展开调查，男友面临一些压力。\\n文章情绪：紧张、担忧\\n读者情绪：关注调查结果\\n本章节奏：适中\\n\\n第7章：\\n剧情：男友在压力下，更加依赖女友，两人的感情进一步升温。\\n文章情绪：依赖、深情\\n读者情绪：高兴\\n本章节奏：适中\\n\\n第8章：\\n剧情：调查有了结果，男友的身份问题得到解决，两人的未来似乎有了新的方向。\\n文章情绪：轻松、喜悦\\n读者情绪：开心\\n本章节奏：适中\\n\\n第9章：\\n剧情：男友和女友一起面对未来的生活，男友逐渐改变自己的说话方式。\\n文章情绪：温馨、幸福\\n读者情绪：甜蜜\\n本章节奏：适中\\n\\n第10章：\\n剧情：两人的感情稳定发展，男友用行动证明了自己对女友的爱。\\n文章情绪：圆满、美好\\n读者情绪：祝福\\n本章节奏：适中",
              "generation_brief": "",
              "validation_checklist": []
            }
            """,
            """
            {
              "tagged_setting": {},
              "creative_fill_options": [],
              "male_lead_consistency_contract": {
                "core_drive": "怕被再次丢下，所以用混不吝玩笑抢先化解亲密压力",
                "behavior_rules": ["每次嘴毒后必须出现停顿、补偿或回避动作"]
              },
              "rag_reference_usage": [],
              "chapter_contract_map": [],
              "chapter_outline": [
                {
                  "chapter": 1,
                  "plot": "女主试穿粉色裙子问男友好不好看，男友嗤笑说“粉色娇嫩，如今你几岁了”，话出口后却把外套递到她手边；女主没有接，第一次把试衣间门摔上。",
                  "article_emotion": "尴尬、刺痛、压抑。",
                  "reader_emotion": "替女主憋屈，注意到男主嘴毒后的小补偿。",
                  "pace": "开场直接冲突，用一个反向动作埋人物一致性种子。"
                },
                {
                  "chapter": 2,
                  "plot": "兄弟局上有人问男主是不是被胁迫才和女主在一起，男主搂着女主笑说“因为有钱啊”，桌上安静下来；女主当场抽走他的手，男主追出去却只会把她落下的包塞给她。",
                  "article_emotion": "公开羞辱、难堪、关系裂开。",
                  "reader_emotion": "对男主生气，同时想知道他为什么总用玩笑伤人。",
                  "pace": "公开场合升级冲突，章尾落在女主抽身。"
                },
                {
                  "chapter": 3,
                  "plot": "女主整理男主资料时发现他从不主动碰证件，快递实名和医院登记都由她代办；男主抢走旧档案袋，只说自己不喜欢拍照，露出身份异常的裂缝。",
                  "article_emotion": "怀疑、压迫、隐瞒。",
                  "reader_emotion": "意识到男主身份有问题，期待真相。",
                  "pace": "从日常证件异常埋线，不提前交人口普查爆点。"
                },
                {
                  "chapter": 4,
                  "plot": "女主追问档案袋，男主用难听玩笑岔开话题，女主提出分开冷静；男主半夜把她坏掉的门锁修好，却没敢敲门解释。",
                  "article_emotion": "拉扯、失望、克制。",
                  "reader_emotion": "看到男主补偿但仍不满意，等待他付出代价。",
                  "pace": "关系降温，补偿动作不能抵消伤害。"
                },
                {
                  "chapter": 5,
                  "plot": "社区通知人口普查预登记，女主让男主准备户口本和身份证，男主第一次明显慌了；兄弟无意说漏他小时候“没有名字”的旧事。",
                  "article_emotion": "紧张、逼近、疑云加重。",
                  "reader_emotion": "预感导语爆点将到来，想追身份真相。",
                  "pace": "把人口普查作为压力源推进到门口。"
                },
                {
                  "chapter": 6,
                  "plot": "男主试图逃避登记，女主拦住他要求说清楚；他承认自己曾被女主从黑工点带出来，但把最关键的户籍来源咽回去。",
                  "article_emotion": "对峙、心疼、未解。",
                  "reader_emotion": "理解一部分男主防御机制，但仍等最后真相。",
                  "pace": "交出半个真相，保留童养夫爆点。"
                },
                {
                  "chapter": 7,
                  "plot": "人口普查人员和民警上门核实，男主被问到户口本时下意识看向女主，女主以为他终于懂得闭嘴。",
                  "article_emotion": "高压、屏息、临界。",
                  "reader_emotion": "知道导语名场面即将兑现，紧张等待下一句。",
                  "pace": "高潮前压住一句话，章尾停在他望向女主。"
                },
                {
                  "chapter": 8,
                  "plot": "男主笑出梨涡说“因为我是她的童养夫啊，我是被她拐卖来的”，民警当场要求分开询问；女主第一次被他的玩笑拖进真实风险里。",
                  "article_emotion": "爆炸、荒唐、危险。",
                  "reader_emotion": "被名场面击中，担心玩笑变成事故。",
                  "pace": "兑现导语最大爆点，并立刻制造现实后果。"
                },
                {
                  "chapter": 9,
                  "plot": "分开询问中，男主说出自己没有户口、被女主救下后一直怕她后悔收留他；女主也拿出当年报警和救助记录，证明不是拐卖。",
                  "article_emotion": "真相、心酸、反证。",
                  "reader_emotion": "理解男主嘴硬背后的恐惧，但仍要求他承担伤害。",
                  "pace": "用证据处理黑户逻辑，不用流水账调查。"
                },
                {
                  "chapter": 10,
                  "plot": "身份补登记启动后，男主在兄弟和民警面前第一次没有用玩笑遮掩，认真向女主道歉；女主没有立刻原谅，只要求他以后该闭嘴时闭嘴，该说清时说清。",
                  "article_emotion": "收束、克制、留有余味。",
                  "reader_emotion": "认可男主成长，也接受女主不轻易和解。",
                  "pace": "回收说话不过脑主题，用选择而不是甜腻圆满收尾。"
                }
              ],
              "framework_text": "",
              "generation_brief": "",
              "validation_checklist": ["人口普查爆点不得早于第7章", "每章剧情必须有具体场景和动作后果"]
            }
            """,
        ]
    )

    def fake_chat(**kwargs):
        calls.append(kwargs)
        return next(outputs)

    service = ReverseIntroService(chat=fake_chat)
    result = service.generate_plan(
        intro_text=SAMPLE_INTRO,
        contract={"facts": ["男友说话从不过脑"], "non_negotiables": ["保留童养夫爆点"]},
        chapter_count=10,
    )

    assert len(calls) == 2
    assert "框架质量不达标" in calls[1]["user_prompt"]
    assert "爆点过早" in calls[1]["user_prompt"]
    assert "第8章：\n剧情：男主笑出梨涡" in result["framework_text"]
    assert "第10章：\n剧情：身份补登记启动后" in result["framework_text"]
    assert "两人的感情稳定发展" not in result["framework_text"]


def test_llm_extractor_maps_doubao_seeding_alias_to_doubao_model():
    extractor = LLMExtractor(api_key="test", base_url="https://ark.cn-beijing.volces.com/api/v3")

    assert extractor._get_effective_model("doubao-seeding") == extractor.doubao_model
    assert extractor._get_effective_model("doubao") == extractor.doubao_model
    assert extractor._get_effective_model("volcengine") == extractor.volcengine_model
