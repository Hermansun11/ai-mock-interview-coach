"""Real Streamlit product acceptance using synthetic interviews and service responses."""

FIXTURES = {
    "zh": {
        "company": "澄川科技", "role": "数据分析师",
        "jd": "维护产品指标体系与周报。使用 SQL 核对数据口径，分析新用户激活路径，并与产品团队确定下一步实验。",
        "question": "讲一次你用数据发现问题并推动改进的经历。你如何判断方案有效？",
        "answer": "我负责周报的数据整理，原来每周需要手工合并三份表。我用 SQL 自动整理数据，每周节省两小时。我逐项对照了四周报表的总数，确认自动化前后的口径一致。",
        "quote": "我用 SQL 自动整理数据，每周节省两小时。",
        "summary": "回答有明确的个人行动、结果和验证步骤。可以补充手工流程的时间基线，以及如何处理口径不一致的例外。",
        "dimensions": [
            ("我负责周报的数据整理", "从明确的个人职责出发，回应了推动改进的问题。", "开头补充手工合表给团队带来的影响。"),
            ("我用 SQL 自动整理数据，每周节省两小时。", "提供了行动和可量化的结果。", "补充耗时基线的计算方法。"),
            ("原来每周需要手工合并三份表", "顺序清楚，先交代旧流程，再说明改动。", "用一句话区分执行步骤和验证步骤。"),
            ("我逐项对照了四周报表的总数", "说明了如何验证一致性，仍缺少异常处理细节。", "举一个总数对不上时的排查例子。"),
        ],
        "strength": "用四周的报表对照核验数据口径。",
        "gap": "缺少耗时基线和计算方式。",
        "plan": "用一句话说明原流程耗时、改动后的耗时和观察周期。",
        "star": ["原周报需要手工合并三份表。", "负责整理周报数据。", "用 SQL 自动处理，并对照历史报表。", "每周节省两小时。", "耗时基线与衡量方法。"],
        "example": "我负责整理周报。原流程每周耗时 [实际基线]。我用 SQL 合并三份表，对照四周报表的总数后，每周节省两小时。",
    },
    "en": {
        "company": "Clearwater Labs", "role": "Data analyst",
        "jd": "Own product metrics, validate definitions with SQL, and analyze onboarding with the product team.",
        "question": "Tell me about a change you made using data. How did you check it worked?",
        "answer": "I owned the weekly report. We used to merge three tables by hand. I automated the merge with SQL and saved two hours a week. I checked four weeks of totals against the old reports.",
        "quote": "I automated the merge with SQL and saved two hours a week.",
        "summary": "You explained your role, the change, and how you checked the result. Add the time baseline and explain how you measured the savings.",
        "dimensions": [
            ("I owned the weekly report.", "The opening makes your personal responsibility clear.", "Say why the manual process mattered to the team."),
            ("I automated the merge with SQL and saved two hours a week.", "The answer gives an action and a measurable outcome.", "Explain how you measured the time savings."),
            ("We used to merge three tables by hand.", "The account moves from the original process to your change.", "Keep the implementation and validation in separate sentences."),
            ("I checked four weeks of totals against the old reports.", "You described a check for consistency.", "Say what you would investigate if the totals differed."),
        ],
        "strength": "The four-week check shows how you verified the output.",
        "gap": "The answer lacks the original time baseline.",
        "plan": "Practice stating the baseline, result, and measurement period in one sentence.",
        "star": ["Three tables were merged by hand.", "Own the weekly report.", "Automated the merge and checked the old totals.", "Saved two hours weekly.", "Measure the time baseline."],
        "example": "I owned the weekly report, which took [actual baseline] before I automated the merge with SQL. I validated four weeks of totals and saved two hours a week.",
    },
}


def showcase_review(data, dimensions):
    return {
        "summary": data["summary"], "strengths": [data["strength"]],
        "improvements": [data["gap"]], "action_plan": [data["plan"]],
        "answer_reviews": [{
            "answer_id": "A1", "question_type": "experience",
            "dimensions": [
                {"dimension": name, "score": score, "evidence_quote": evidence,
                 "explanation": assessment, "suggestion": suggestion}
                for name, score, (evidence, assessment, suggestion) in zip(dimensions, (4, 4, 5, 3), data["dimensions"], strict=True)
            ],
            "strengths": [data["strength"]], "improvements": [data["gap"]],
            "star": dict(zip(("situation", "task", "action", "result", "missing"), data["star"], strict=True)),
        }],
        "improved_answer": {"answer_id": "A1", "text": data["example"]},
    }


def check_product_views(browser, base_url, fake_realtime, screenshots, *, variants=None,
                        capture_hook=None, video_dir=None):
    from pathlib import Path
    import re

    from playwright.sync_api import expect

    root = Path(__file__).resolve().parents[1]
    variants = variants or (("zh", "desktop", (1440, 900)), ("en", "mobile", (390, 844)))
    for language, name, size in variants:
        en = language == "en"
        def t(zh, english):
            return english if en else zh

        content = FIXTURES[language]
        video = {"record_video_dir": str(video_dir), "record_video_size": {"width": size[0], "height": size[1]}} if video_dir else {}
        context = browser.new_context(viewport={"width": size[0], "height": size[1]}, is_mobile=name == "mobile", has_touch=name == "mobile", reduced_motion="reduce", **video)
        context.add_init_script(fake_realtime)
        context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base_url + "/") else route.abort())
        page = context.new_page()
        page.set_default_timeout(9000)

        def capture(section):
            assert page.evaluate("""() => {
                const main = document.querySelector('[data-testid=stMain]');
                return document.documentElement.scrollWidth <= innerWidth + 1 && main.scrollWidth <= main.clientWidth + 1;
            }"""), (section, name)
            if screenshots is not None:
                main = page.locator('[data-testid="stMain"]')
                main.evaluate("(main) => { main.scrollTop = 0; }")
                if section != "room" or en:
                    height = main.evaluate("(main) => main.scrollHeight")
                    page.set_viewport_size({"width": size[0], "height": max(size[1], min(5600, height + 16))})
                    main.evaluate("(main) => { main.scrollTop = 0; }")
                page.screenshot(path=screenshots / f"{section}-{name}.png", animations="disabled")
                page.set_viewport_size({"width": size[0], "height": size[1]})
            if capture_hook is not None:
                capture_hook(page, section, language)

        with context:
            page.goto(f"{base_url}/?showcase={language}")
            records = page.get_by_text(t("记录", "Records"), exact=True)
            if en:
                page.get_by_text("English", exact=True).click()
            records.click()
            expect(page.get_by_role("heading", name=t("还没有模拟面试记录", "No simulation records yet"))).to_be_visible()
            page.get_by_role("button", name=t("去准备面试", "Prepare an interview")).click()
            page.locator("input[type=file]").set_input_files(root / "samples/data_analyst_resume.pdf")
            expect(page.get_by_label(t("简历文字预览（可编辑）", "Resume text (review and edit)"))).to_have_value(re.compile("Candidate sample"))
            for label, value in (
                (t("公司名称", "Company"), content["company"]),
                (t("准备面试的岗位", "Target role"), content["role"]),
                (t("岗位 JD（选填）", "Job description (optional)"), content["jd"]),
            ):
                field = page.get_by_label(label, exact=True)
                field.fill(value)
                field.press("Tab")
                expect(field).to_have_value(value)
            capture("preparation")
            page.get_by_role("button", name=t("确认面试资料", "Confirm interview details")).click()
            page.get_by_role("button", name=t("搜索公开面经", "Search public interview references")).click()
            page.get_by_role("button", name=t("整理面经摘要", "Summarize interview references")).click()
            expect(page.get_by_text("Fixture research summary", exact=True)).to_be_visible()
            if en:
                page.get_by_text("Finish answer manually", exact=True).click()
            page.get_by_role("button", name=t("初始化安全语音连接", "Initialize secure voice connection")).click()
            page.get_by_role("button", name=t("开始面试", "Start interview"), exact=True).click()
            expect(page.get_by_text(t("实时面试进行中", "Interview in progress"), exact=True)).to_be_visible()
            page.evaluate("""question => {
                window.fixtureHoldPlayback = true;
                voiceFixture.create('product');
                voiceFixture.emit('response.output_audio.delta',{response_id:'product',delta:'AAAAAA=='});
                voiceFixture.emit('response.output_audio_transcript.done',{response_id:'product',item_id:'q',transcript:question});
                voiceFixture.emit('response.done',{response:{id:'product',status:'completed'}});
            }""", content["question"])
            expect(page.get_by_text(t("麦克风已暂停", "Microphone paused"), exact=True)).to_be_visible()
            if en:
                expect(page.get_by_role("button", name="Finish current answer")).to_be_disabled()
            capture("room")
            page.evaluate("fixtureFinishPlayback()")
            expect(page.get_by_text(t("麦克风已开启", "Microphone on"), exact=True)).to_be_visible()
            if en:
                expect(page.get_by_role("button", name="Finish current answer")).to_be_enabled()
                page.evaluate("voiceFixture.speak()")
                page.get_by_role("button", name="Finish current answer").click()
                page.wait_for_function("voiceFixture.requests().some(event => event.type === 'input_audio_buffer.commit')")
            page.evaluate("""answer => {
                voiceFixture.emit('input_audio_buffer.committed',{item_id:'a'});
                voiceFixture.emit('conversation.item.input_audio_transcription.completed',{item_id:'a',transcript:answer});
            }""", content["answer"])
            page.get_by_role("button", name=t("结束面试", "End interview"), exact=True).click()
            page.get_by_role("button", name=t("确认结束面试", "Confirm end interview")).click()
            expect(page.get_by_text(t("转写已保存", "Transcript saved"), exact=True)).to_be_visible()
            page.get_by_role("button", name=t("查看记录", "View records")).click()
            expect(page.get_by_role("heading", name=t("面试记录", "Interview records"), exact=True)).to_be_visible()
            expect(page.get_by_text(content["answer"], exact=True)).to_be_visible()
            with page.expect_download() as transcript:
                page.get_by_role("button", name=t("下载文字记录", "Download transcript")).click()
            assert content["answer"] in transcript.value.path().read_text(encoding="utf-8")
            capture("records")
            page.get_by_role("button", name=t("生成复盘", "Generate review")).click()
            expect(page.get_by_role("heading", name=t("AI 复盘报告", "AI interview report"))).to_be_visible()
            expect(page.locator(".mm-report-score")).to_contain_text("4.00")
            expect(page.locator(".mm-answer-voice")).to_contain_text(content["answer"])
            expect(page.locator(".mm-dimension-quote").nth(1)).to_contain_text(content["quote"])
            expect(page.get_by_role("heading", name=t("STAR 经历题分析", "STAR analysis"))).to_be_visible()
            expect(page.get_by_role("heading", name=t("参考回答", "Example answer"))).to_be_visible()
            with page.expect_download() as review:
                page.get_by_role("button", name=t("下载评分复盘", "Download feedback")).click()
            exported = review.value.path().read_text(encoding="utf-8")
            assert content["answer"] in exported and content["quote"] in exported
            capture("report")
            page.get_by_role("button", name=t("返回面试记录", "Back to records")).click()
            page.get_by_role("button", name=t("查看 AI 复盘", "View AI report")).click()
            expect(page.get_by_text(content["summary"], exact=True)).to_be_visible()
        print(f"PASS full product at {size[0]} × {size[1]} ({language}): empty state, prepare, voice, history, bound AI review and both downloads", flush=True)
