import unittest
from unittest.mock import patch

from services.detector_service import check_news
from services.story_summary import (Rejected, TemporaryError, addresses_question, cached_answer, compact, excerpts,
                                    review, summarize)


QUESTION = "DID KKR BOT BEN STOKES IN IPL AUCTION FOR THE 2027 IPL SEASON?"
SOURCE = dict(title="IPL 2027", date="", reason="Article text checked")
SALE = "Ben Stokes was sold to Kolkata Knight Riders for ₹14 crore at the IPL 2027 auction."


def answer(question, *texts):
    return summarize(question, False, [dict(title="", date="") for _ in texts],
                     [[t] for t in texts], allow_ai=False)


class SharedQuestionPipeline(unittest.TestCase):
    @patch("services.detector_service.read", return_value=[])
    @patch("services.detector_service.discover", return_value=([], []))
    def test_no_preselected_urls_or_answers(self, lookup, read):
        for q in [QUESTION, "Who is the captain of KKR?", "Is Rivers the mayor of Delta?",
                  "Did KKR buy Ben Stokes at the 2020 IPL auction?", "Who hosted Bigg Boss Bangla in 2026?"]:
            with self.subTest(question=q):
                result = check_news(q)
                self.assertEqual(result["sources"], [])
                self.assertEqual(result["verdict"], "No evidence found")
                self.assertFalse(result["summary_sources"])
        self.assertEqual(lookup.call_count, 5)
        read.assert_not_called()

    @patch("services.detector_service.discover")
    @patch("services.story_summary.chat")
    def test_different_questions_get_the_same_search_and_citation_checks(self, chat, lookup):
        cached_answer.cache_clear()
        self.addCleanup(cached_answer.cache_clear)
        for q, line, summary in [
            (QUESTION, SALE, "Yes, Kolkata Knight Riders acquired Ben Stokes for ₹14 crore for IPL 2027."),
            ("Who is the captain of KKR?", "KKR named Sample Player as its captain.", "Sample Player leads KKR as captain."),
            ("Who discovered radium?", "Marie Curie and Pierre Curie discovered radium together.",
             "The discovery of radium was the work of Marie Curie and Pierre Curie."),
            ("Did Apollo 11 land on Mars in 1969?", "Apollo 11 landed on the Moon on July 20, 1969.",
             "In 1969, Apollo 11 touched down on the Moon."),
        ]:
            with self.subTest(q=q):
                lookup.return_value = ([dict(title="Publisher report", url="https://example.org/item",
                                              host="example.org", publisher="Daily", date="", extracted=[line])], [])
                chat.return_value = dict(status="answer", sentences=[dict(text=summary, ids=[1])])
                r = check_news(q)
                self.assertEqual(r["summary"], summary)
                self.assertEqual(r["summary_sources"], [1])
                self.assertEqual(r["sources"][0]["summary_quotes"], [line])
                self.assertEqual(r["claims"], [])
        self.assertEqual(chat.call_count, 4)

    def test_no_inference_from_a_bid_prediction_or_different_object(self):
        q = "Did KKR buy Ben Stokes in IPL 2027?"
        for line in ("KKR bid for Ben Stokes at IPL 2027.",
                     "Rumours that KKR bought Ben Stokes at IPL 2027 were denied.",
                     "KKR bought Sam Curran in IPL 2027 after a bid for Ben Stokes.",
                     "KKR bought Ben Stokes in 2020 and another player in IPL 2027.",
                     "Who bought Ben Stokes in IPL 2027?",
                     "KKR did not buy Ben Stokes in IPL 2027."):
            with self.subTest(line=line):
                self.assertFalse(answer(q, line)["summary_sources"])
        self.assertFalse(answer(QUESTION.replace("2027", "2020"), SALE)["summary_sources"])

    def test_generic_transactions(self):
        for q, line, actor in [
            ("Did KKR buy Ben Stokes in IPL 2027?", SALE, "Kolkata Knight Riders"),
            ("Did Acme buy Cedar Labs in 2021?", "Cedar Labs was sold to Acme for $12 million in 2021.", "Acme"),
            ("Did Delta hire Jane Doe in 2024?", "Delta recruited Jane Doe in 2024.", "Delta"),
        ]:
            with self.subTest(q=q):
                result = answer(q, line)
                self.assertTrue(result["summary"].startswith("Yes."))
                self.assertIn(actor, result["summary"])
                self.assertEqual(result["summary_sources"], [1])

class DirectQuestions(unittest.TestCase):
    def test_passive_correction_requires_a_named_pair(self):
        question = "Did Westshore hire Alex Kim for the 2025 fellowship?"
        source = dict(id=1, title="Fellowship 2025; other posts expected soon",
                      text="Alex Kim, Lee Roy and Jan Yu (all Eastside), and Tara Shaw (Lakeside) "
                           "have already been hired by their respective groups.")
        data = dict(question=question, passages=[source])
        for suffix, keep in [(" rather than hired by Westshore", ""), (" for the 2025 fellowship", " for the 2025 fellowship")]:
            sentence = "Alex Kim was already hired by Eastside"
            draft = dict(text="No, " + sentence + suffix + ".", ids=[1])
            result = review(dict(status="answer", sentences=[draft]), data)
            self.assertEqual(result[0]["text"], sentence + keep + ".")
        for wrong in ("Westshore", "Lakeside", "Northside"):
            with self.subTest(actor=wrong), self.assertRaises(Rejected):
                review(dict(status="answer", sentences=[dict(
                    text=f"No, Alex Kim was hired by {wrong}.", ids=[1])]), data)
        source["text"] = "Alex Kim was reportedly hired by Eastside."
        with self.assertRaises(Rejected):
            review(dict(status="answer", sentences=[dict(text="No, Alex Kim was hired by Eastside.", ids=[1])]), data)

    @patch("services.story_summary.chat")
    def test_unsupported_negative_question_gets_an_evidence_gap(self, chat):
        cached_answer.cache_clear()
        self.addCleanup(cached_answer.cache_clear)
        chat.return_value = dict(status="answer", sentences=[
            dict(text="The south wing stayed open.", ids=[1])])
        result = summarize("Which wing wasn't renovated?", False, [dict(title="Hall repairs", date="")],
                           [["The south wing of the hall stayed open throughout the repairs."]])
        self.assertIn("do not establish", result["summary"])
        self.assertFalse(result["summary_sources"])

    def test_complete_facts_can_be_shortened_without_copying_long_modifiers(self):
        for q, line, answer in [
            ("Who has editorial control over all of the official publications of the association?",
             "Northwind has editorial control over all official publications of the association.",
             "Northwind has editorial control."),
            ("What building was dedicated to the memory of the founders?",
             "The Hill Building was dedicated to the memory of the founders in June.",
             "It was the Hill Building."),
            ("Did Beacon hire Jamie Day in 2024?",
             "Beacon hired London architect Jamie Day for the new project in 2024.",
             "Yes, Beacon hired Jamie Day."),
        ]:
            with self.subTest(q=q):
                data = dict(question=q, passages=[dict(id=1, text=line)])
                draft = ("Yes, " if q.startswith("Did") else "") + line
                result = review(dict(status="answer", sentences=[dict(text=draft, ids=[1])]), data)
                self.assertEqual(result[0]["text"], answer)

    def test_explicit_alternative_without_unsupported_denial(self):
        data = dict(question="Did Atlas acquire Cedar Labs in 2024?", passages=[
            dict(id=1, text="In 2024, Beacon acquired Cedar Labs for five million dollars.")])
        draft = dict(text="No, Beacon acquired Cedar Labs in 2024.", ids=[1])
        result = review(dict(status="answer", sentences=[draft]), data)
        self.assertEqual(result[0]["text"], "Beacon acquired Cedar Labs in 2024.")
        for bad in ("No, Beacon did not acquire Cedar Labs.", "No, Atlas acquired Cedar Labs.", "No, Beacon sold Cedar Labs."):
            with self.assertRaises(Rejected):
                review(dict(status="answer", sentences=[dict(text=bad, ids=[1])]), data)

    def test_only_redundant_markers_can_be_removed(self):
        data = dict(question="Who founded the lab?", passages=[dict(id=1, text="Mira Das founded the new lab in 1998.")])
        entry = dict(text="The lab's founder was Mira Das [1].", ids=[1])
        result = review(dict(status="answer", sentences=[entry]), data)
        self.assertEqual(result, [dict(text="The lab's founder was Mira Das.", ids=[1])])
        with self.assertRaises(Rejected):
            review(dict(status="answer", sentences=[dict(entry, text="It was Mira Das [9].")]), data)

    @patch("services.story_summary.time.sleep")
    @patch("services.story_summary.chat")
    def test_temporary_failure_retries_once(self, chat, sleep):
        cached_answer.cache_clear()
        self.addCleanup(cached_answer.cache_clear)
        chat.side_effect = [TemporaryError("Temporary outage"), dict(status="answer", sentences=[
            dict(text="A burst pipe caused the closure.", ids=[1])])]
        result = summarize("Why did the library close?", False, [dict(title="", date="")],
                           [["The library closed because a pipe burst."]])
        self.assertIn("pipe", result["summary"])
        self.assertEqual(chat.call_count, 2)
        sleep.assert_called_once()

    def test_negation_in_a_later_clause_preserves_time(self):
        row = dict(text="Trolleys became popular in the 1890s but are no longer used.", id=1)
        data = dict(question="In what decade did trolleys become popular?", passages=[row])
        result = review(dict(status="answer", sentences=[dict(
            text="Trolleys became popular in the 1890s.", ids=[1])]), data)
        self.assertEqual(result[0]["text"], "In the 1890s, trolleys became popular.")
        with self.assertRaises(Rejected):
            review(dict(status="answer", sentences=[dict(text="Trolleys are used today.", ids=[1])]), data)
        self.assertFalse(addresses_question("Which route was not cancelled?", "The route to York ran.", "The route to York ran."))

    def test_dated_state_is_kept_separate_from_later_change(self):
        q = "In what decade were pagers widely used?"
        source = "Pagers became popular in the 1990s but are no longer widely used."
        data = dict(question=q, passages=[dict(id=1, text=source)])
        draft = dict(status="answer", sentences=[dict(text="Pagers were widely used during the 1990s.", ids=[1])])
        self.assertEqual(review(draft, data)[0]["text"], "In the 1990s, pagers became popular.")
        for line in (source.replace("1990s", "1980s"), source.replace("became popular", "were manufactured"),
                     source.replace("became popular", "reportedly became popular")):
            with self.subTest(line=line), self.assertRaises(Rejected):
                review(draft, dict(question=q, passages=[dict(id=1, text=line)]))

    def test_no_date_from_unrelated_paragraphs(self):
        rows = ["Orion acquired Atlas.", "The merger added new jobs.", "The site was last updated in 2015."]
        self.assertFalse(any("acquired" in r["text"] for r in excerpts(
            "Did Orion acquire Atlas in 2015?", [dict(title="Business", date="")], [rows])))

    def test_rewrite_prioritizes_alternatives_without_renumbering(self):
        rows = [dict(id=1, text="The river rose after rain."), dict(id=2, text="Rain raised water levels.")]
        data = dict(question="Why did the river rise?", passages=rows)
        self.assertEqual([r["id"] for r in compact(data)["passages"]], [1, 2])
        retry = compact(dict(data, copied_ids=[1]))
        self.assertEqual([r["id"] for r in retry["passages"]], [2, 1])
        self.assertEqual(rows[0]["text"], retry["passages"][1]["text"])

    def test_new_wording_from_explicit_relationships(self):
        for question, line, expected in [
            ("Who wrote Northanger Abbey?", "Jane Austen wrote Northanger Abbey.", "Jane Austen"),
            ("Where were the Winter Games held?", "The Winter Games were held in Oslo.", "Oslo"),
            ("When was the stadium opened?", "The stadium was opened on 12 May 2025.", "12 May 2025"),
            ("Who won the 2022 World Cup?", "Argentina won the 2022 World Cup in Qatar.", "Argentina"),
            ("Did France win the 2022 World Cup?", "Argentina won the 2022 World Cup, beating France in the final.", "No. Argentina"),
            ("What is the capital of Australia?", "Canberra is the capital city of Australia.", "Canberra"),
        ]:
            with self.subTest(question=question):
                r = answer(question, line)
                self.assertIn(expected, r["summary"])
                self.assertNotIn(line, r["summary"])
                self.assertEqual(r["summary_sources"], [1])

    def test_unsupported_detail_can_be_removed_from_a_complete_answer(self):
        line = "The agency launched its new weather satellite on Thursday."
        first = dict(text="Yes, the agency launched a weather satellite.", ids=[1])
        extra = dict(text="The launch took place in 2026.", ids=[1])
        cached_answer.cache_clear()
        self.addCleanup(cached_answer.cache_clear)
        with patch("services.story_summary.chat", return_value=dict(status="answer", sentences=[first, extra])) as chat:
            r = summarize("Did the agency launch a weather satellite?", False, [dict(title="", date="")], [[line]])
            self.assertEqual(r["summary"], first["text"])
            self.assertEqual(chat.call_count, 1)
        data = dict(question="When did the agency launch a weather satellite?", passages=[dict(id=1, text=line)])
        with self.assertRaises(Rejected):
            review(dict(status="answer", sentences=[first, extra]), data)
        with self.assertRaises(Rejected):
            review(dict(status="conflict", sentences=[first, extra]), data)

    def test_no_answers_from_wrong_options_or_wrong_detail(self):
        bad = "Rationale: The option was incorrect. India won seven gold medals."
        self.assertEqual(excerpts("How many medals did India win?", [SOURCE], [[bad]]), [])
        self.assertFalse(addresses_question("How many medals in 2024?", "India competed in 2024.", "India competed in 2024."))
        self.assertFalse(addresses_question("Did India win the tournament?", "India hosted the tournament.", "India hosted the tournament."))
        self.assertFalse(answer("Who wrote Hamlet?", "William Shakespeare reportedly wrote Hamlet.")["summary_sources"])
        self.assertFalse(answer("Who wrote Hamlet?", "William Shakespeare wrote Hamlet.",
                                "John Smith wrote Hamlet.")["summary_sources"])

    def test_zero_is_a_count_only_for_the_requested_item(self):
        data = dict(question="How many tickets did the museum sell in 2025?",
                    passages=[dict(id=1, text="The museum hosted several events in 2025 but sold no tickets.")])
        for count in ("zero", "0", "no"):
            draft = dict(text=f"The museum sold {count} tickets in 2025.", ids=[1])
            with self.subTest(count=count):
                self.assertEqual(review(dict(status="answer", sentences=[draft]), data), [draft])
        for line in ("The museum sold no postcards in 2025.", "There is no evidence about ticket sales in 2025.",
                     "No, the museum sold tickets in 2025.", "The museum sold 3 tickets in 2025."):
            data["passages"][0]["text"] = line
            for count in ("zero", "0", "no"):
                with self.subTest(line=line, count=count), self.assertRaises(Rejected):
                    review(dict(status="answer", sentences=[dict(
                        text=f"The museum sold {count} tickets in 2025.", ids=[1])]), data)

    def test_distinguish_followup_from_original_crash(self):
        q = "Were there protests in West Bengal over the police encounter of the truck driver in the Nadia accident?"
        self.assertFalse(addresses_question(q, "Police shot a truck driver.", "Police shot the truck driver."))
        line = ("Truck and bus drivers held protests in parts of West Bengal after a lorry driver "
                "was killed in a police encounter, a police officer said.")
        self.assertFalse(answer(q, line)["summary_sources"])
        facts = line + " The driver had been killed in a police encounter after the Nadia accident."
        self.assertTrue(addresses_question(q, "Drivers held protests in West Bengal.", facts))

    def test_disputed_measurement(self):
        q = "How strong was the 2011 Tohoku earthquake?"
        result = answer(q, "The 2011 Tohoku earthquake was a magnitude 9.0 event.",
                        "The magnitude 9.1 Tohoku earthquake occurred in March 2011.")
        self.assertEqual(result["summary_basis"], "Different accounts")
        self.assertIn("9.0 and 9.1", result["summary"])

    @patch.dict("os.environ", {"NEWSGUARD_GEMINI_KEY": "test-key"})
    @patch("services.story_summary.generate")
    def test_previews_and_diagnostics(self, model):
        sources = [dict(reason="Feed description only", title="KKR captain", date="")]
        body = [["A commentator warns against KKR captaincy."]]
        query = "Is Hardik Pandya KKR captain?"
        self.assertIn("Only previews", summarize(query, False, sources, body)["summary_basis"])
        model.assert_not_called()
        sources[0]["reason"] = "Article text checked"
        body = [["KKR announced the captain at the press conference."]]
        model.return_value = [dict(text="Yes.", ids=[9])]
        self.assertIn("invalid citation", summarize(query, False, sources, body)["summary_basis"])
