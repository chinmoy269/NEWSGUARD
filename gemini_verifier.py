import os
import json
import re

from dotenv import load_dotenv
from google import genai


# ============================================================
# LOAD ENVIRONMENT VARIABLES
# ============================================================

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")


# ============================================================
# CHECK API KEY
# ============================================================

if not GEMINI_API_KEY:
    print("WARNING: GEMINI_API_KEY was not found in .env")
    client = None
else:
    try:
        client = genai.Client(api_key=GEMINI_API_KEY)
        print("Gemini verifier loaded successfully.")
    except Exception as e:
        client = None

        print("\n========================================")
        print("GEMINI CLIENT INITIALIZATION ERROR")
        print("========================================")
        print("Error type:", type(e).__name__)
        print("Error message:", str(e))
        print("========================================")


# ============================================================
# GEMINI VERIFICATION FUNCTION
# ============================================================

def verify_with_gemini(title, article_text, evidence_articles=None):

    print("\n========================================")
    print("STARTING GEMINI EVIDENCE ANALYSIS")
    print("========================================")

    # --------------------------------------------------------
    # Check Gemini client
    # --------------------------------------------------------

    if client is None:

        print("Gemini status: error")
        print("Reason: Gemini client is not initialized.")

        return {
            "status": "error",
            "verdict": "UNCERTAIN",
            "confidence": 0,
            "explanation": "Gemini API client is not available.",
            "supporting_points": [],
            "contradicting_points": [],
            "sources": []
        }

    # --------------------------------------------------------
    # Clean inputs
    # --------------------------------------------------------

    title = str(title or "").strip()
    article_text = str(article_text or "").strip()

    # Limit article size to avoid extremely large prompts
    article_text = article_text[:20000]

    # --------------------------------------------------------
    # Prepare evidence
    # --------------------------------------------------------

    evidence_text = ""

    if evidence_articles:

        for index, article in enumerate(evidence_articles, start=1):

            source = article.get("source", "")
            article_title = article.get("title", "")
            description = article.get("description", "")
            url = article.get("url", "")

            evidence_text += f"""
SOURCE {index}
Publisher: {source}
Title: {article_title}
Description: {description}
URL: {url}
----------------------------------------
"""

    else:

        evidence_text = """
No independent evidence sources were found.
"""


    # ========================================================
    # GEMINI PROMPT
    # ========================================================

    prompt = f"""
You are a professional news verification assistant.

Your task is to evaluate whether the provided news article is likely
supported by the available evidence.

IMPORTANT RULES:

1. Do NOT invent facts.
2. Do NOT invent sources.
3. Do NOT assume an article is fake merely because there are no
   supporting sources.
4. Distinguish between:
   - evidence supporting the article
   - evidence contradicting the article
   - partially related evidence
   - insufficient evidence
5. Use ONLY the article and evidence supplied below.
6. If the evidence is insufficient, return UNCERTAIN.
7. Do not treat the publisher of the original article as an
   independent confirming source.
8. Consider whether the evidence actually discusses the same event,
   people, claims, dates, locations or facts.
9. Do not rely only on matching keywords.
10. Be conservative.

The final verdict must be one of:

REAL
FAKE
UNCERTAIN

Return a confidence value between 0 and 100.

Return ONLY valid JSON.

Required JSON format:

{{
    "verdict": "REAL",
    "confidence": 85,
    "explanation": "Short explanation of the reasoning.",
    "supporting_points": [
        "Evidence supporting the article."
    ],
    "contradicting_points": [
        "Evidence contradicting the article."
    ]
}}

============================================================
ARTICLE TITLE
============================================================

{title}

============================================================
ARTICLE TEXT
============================================================

{article_text}

============================================================
AVAILABLE EVIDENCE
============================================================

{evidence_text}

============================================================
FINAL INSTRUCTIONS
============================================================

Analyze the article against the available evidence.

If independent evidence strongly confirms the important claims,
the verdict can be REAL.

If reliable evidence strongly contradicts the important claims,
the verdict can be FAKE.

If evidence is weak, incomplete, unrelated or unavailable,
the verdict should be UNCERTAIN.

Return ONLY JSON.
"""


    # ========================================================
    # CALL GEMINI
    # ========================================================

    try:

        print("Sending evidence to Gemini...")

        response = client.models.generate_content(
            model="gemini-3.7-flash",
            contents=prompt
        )

        # ----------------------------------------------------
        # Get response text
        # ----------------------------------------------------

        response_text = getattr(response, "text", None)

        if not response_text:

            print("\n========================================")
            print("GEMINI EMPTY RESPONSE")
            print("========================================")
            print("Gemini returned no text.")
            print("Raw response:", response)
            print("========================================")

            return {
                "status": "error",
                "verdict": "UNCERTAIN",
                "confidence": 0,
                "explanation": "Gemini returned an empty response.",
                "supporting_points": [],
                "contradicting_points": [],
                "sources": []
            }

        response_text = response_text.strip()

        print("\nGemini raw response:")
        print(response_text)

        # ----------------------------------------------------
        # Remove Markdown code fences if Gemini adds them
        # ----------------------------------------------------

        response_text = re.sub(
            r"^```json\s*",
            "",
            response_text,
            flags=re.IGNORECASE
        )

        response_text = re.sub(
            r"^```\s*",
            "",
            response_text
        )

        response_text = re.sub(
            r"\s*```$",
            "",
            response_text
        )

        response_text = response_text.strip()

        # ----------------------------------------------------
        # Extract JSON if extra text exists
        # ----------------------------------------------------

        json_start = response_text.find("{")
        json_end = response_text.rfind("}")

        if json_start != -1 and json_end != -1:

            response_text = response_text[
                json_start:json_end + 1
            ]

        # ----------------------------------------------------
        # Parse JSON
        # ----------------------------------------------------

        try:

            result = json.loads(response_text)

        except json.JSONDecodeError as e:

            print("\n========================================")
            print("GEMINI JSON PARSING ERROR")
            print("========================================")
            print("Error:", str(e))
            print("Response received:")
            print(response_text)
            print("========================================")

            return {
                "status": "error",
                "verdict": "UNCERTAIN",
                "confidence": 0,
                "explanation": "Gemini returned an invalid JSON response.",
                "supporting_points": [],
                "contradicting_points": [],
                "sources": []
            }


        # ====================================================
        # VALIDATE RESULT
        # ====================================================

        verdict = str(
            result.get("verdict", "UNCERTAIN")
        ).upper().strip()

        if verdict not in ["REAL", "FAKE", "UNCERTAIN"]:
            verdict = "UNCERTAIN"


        # ----------------------------------------------------
        # Confidence
        # ----------------------------------------------------

        try:

            confidence = float(
                result.get("confidence", 0)
            )

        except (TypeError, ValueError):

            confidence = 0


        confidence = max(
            0,
            min(100, confidence)
        )


        # ----------------------------------------------------
        # Explanation
        # ----------------------------------------------------

        explanation = str(
            result.get(
                "explanation",
                "No explanation was provided."
            )
        )


        # ----------------------------------------------------
        # Supporting points
        # ----------------------------------------------------

        supporting_points = result.get(
            "supporting_points",
            []
        )

        if not isinstance(supporting_points, list):
            supporting_points = []


        # ----------------------------------------------------
        # Contradicting points
        # ----------------------------------------------------

        contradicting_points = result.get(
            "contradicting_points",
            []
        )

        if not isinstance(contradicting_points, list):
            contradicting_points = []


        # ====================================================
        # SUCCESS
        # ====================================================

        print("\n========================================")
        print("GEMINI ANALYSIS SUCCESS")
        print("========================================")
        print("Gemini verdict:", verdict)
        print("Gemini confidence:", confidence)
        print("========================================")


        return {
            "status": "success",
            "verdict": verdict,
            "confidence": confidence,
            "explanation": explanation,
            "supporting_points": supporting_points,
            "contradicting_points": contradicting_points,
            "sources": evidence_articles or []
        }


    # ========================================================
    # GEMINI API ERROR
    # ========================================================

    except Exception as e:

        print("\n========================================")
        print("GEMINI API ERROR")
        print("========================================")
        print("Error type:", type(e).__name__)
        print("Error message:", str(e))
        print("========================================")

        return {
            "status": "error",
            "verdict": "UNCERTAIN",
            "confidence": 0,
            "explanation": (
                f"Gemini verification failed: {str(e)}"
            ),
            "supporting_points": [],
            "contradicting_points": [],
            "sources": []
        }


# ============================================================
# SIMPLE DIRECT TEST
# ============================================================

if __name__ == "__main__":

    print("\n========================================")
    print("RUNNING GEMINI VERIFIER DIRECT TEST")
    print("========================================")

    test_title = (
        "India's Supreme Court is located in New Delhi"
    )

    test_article = """
    The Supreme Court of India is the highest judicial court
    in the country. It is located on Tilak Marg in New Delhi.
    The court was inaugurated in 1950.
    """

    test_evidence = [
        {
            "source": "Example Source",
            "title": "Supreme Court of India",
            "description": (
                "The Supreme Court of India is located in New Delhi."
            ),
            "url": "https://example.com"
        }
    ]

    result = verify_with_gemini(
        test_title,
        test_article,
        test_evidence
    )

    print("\n========================================")
    print("DIRECT TEST RESULT")
    print("========================================")

    print(json.dumps(
        result,
        indent=4,
        ensure_ascii=False
    ))

    print("========================================")