from flask import Flask, render_template, request
import os
import joblib
import re
from difflib import SequenceMatcher
from urllib.parse import urlparse

from services.news_api import (
    get_top_headlines,
    search_news,
    search_related_news
)

from article_extractor import extract_article


# ==================================================
# GEMINI VERIFIER
# ==================================================

try:

    from gemini_verifier import verify_with_gemini

    GEMINI_AVAILABLE = True

    print(
        "Gemini verifier loaded successfully."
    )

except Exception as e:

    GEMINI_AVAILABLE = False

    verify_with_gemini = None

    print(
        "WARNING: Gemini verifier could not be loaded."
    )

    print(e)


app = Flask(__name__)


# ==================================================
# LOAD FAKE NEWS MODEL
# ==================================================

MODEL_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "ml",
    "fake_news_model.pkl"
)


try:

    model = joblib.load(
        MODEL_PATH
    )

    print(
        "Fake News Detection Model loaded successfully."
    )

    print(
        "Model path:",
        MODEL_PATH
    )

except Exception as e:

    model = None

    print(
        "WARNING: Could not load fake news model."
    )

    print(e)


# ==================================================
# TEXT CLEANING
# ==================================================

def clean_text(text):

    if not text:

        return ""

    text = str(
        text
    ).lower()

    text = re.sub(
        r"[^a-z0-9\s]",
        " ",
        text
    )

    text = re.sub(
        r"\s+",
        " ",
        text
    ).strip()

    return text


# ==================================================
# TITLE SIMILARITY
# ==================================================

def title_similarity(
    title1,
    title2
):

    title1 = clean_text(
        title1
    )

    title2 = clean_text(
        title2
    )

    if not title1 or not title2:

        return 0

    return SequenceMatcher(
        None,
        title1,
        title2
    ).ratio()


# ==================================================
# IMPORTANT WORDS
# ==================================================

def important_words(text):

    text = clean_text(
        text
    )

    words = text.split()

    stop_words = {

        "the",
        "a",
        "an",
        "and",
        "or",
        "but",
        "for",
        "from",
        "with",
        "into",
        "about",
        "after",
        "before",
        "during",
        "this",
        "that",
        "these",
        "those",
        "has",
        "have",
        "had",
        "was",
        "were",
        "is",
        "are",
        "been",
        "being",
        "to",
        "of",
        "in",
        "on",
        "at",
        "by",
        "as",
        "it",
        "its",
        "their",
        "his",
        "her",
        "will",
        "would",
        "could",
        "should"
    }

    return {

        word

        for word in words

        if (
            len(word) >= 4
            and word not in stop_words
        )

    }


# ==================================================
# KEYWORD SIMILARITY
# ==================================================

def keyword_similarity(
    title1,
    title2
):

    words1 = important_words(
        title1
    )

    words2 = important_words(
        title2
    )

    if not words1 or not words2:

        return 0

    common_words = (
        words1.intersection(
            words2
        )
    )

    total_words = (
        words1.union(
            words2
        )
    )

    if not total_words:

        return 0

    return (
        len(common_words)
        /
        len(total_words)
    )


# ==================================================
# NORMALIZE SOURCE
# ==================================================

def normalize_source(
    source
):

    if not source:

        return ""

    source = str(
        source
    ).lower()

    source = re.sub(
        r"[^a-z0-9]",
        "",
        source
    )

    return source


# ==================================================
# GET DOMAIN
# ==================================================

def get_domain(url):

    if not url:

        return ""

    try:

        parsed = urlparse(
            str(url)
        )

        domain = (
            parsed.netloc
            .lower()
            .replace(
                "www.",
                ""
            )
            .split(":")[0]
            .strip()
        )

        return domain

    except Exception:

        return ""


# ==================================================
# SOURCE VERIFICATION
# ==================================================

def verify_news(
    title,
    original_article_url="",
    article_text=""
):

    supporting_sources = []

    contradicting_sources = []

    unclear_sources = []

    related_articles = []

    gemini_result = None


    if not title:

        return {

            "verification_score": 50,

            "supporting": [],

            "contradicting": [],

            "unclear": [],

            "related_articles": [],

            "gemini": None

        }


    print()

    print(
        "========================================"
    )

    print(
        "STARTING CROSS-SOURCE VERIFICATION"
    )

    print(
        "========================================"
    )

    print(
        "Searching related sources for:"
    )

    print(title)


    # ==================================================
    # SEARCH RELATED ARTICLES
    # ==================================================

    try:

        print()

        print(
            "SEARCHING THE FREE WEB"
        )

        print(
            "========================================"
        )

        result = search_related_news(

            title,

            article_text,

            original_article_url

        )

        related_articles = result.get(
            "articles",
            []
        )

    except Exception as e:

        print(
            "Verification search error:",
            e
        )

        related_articles = []


    print()

    print(
        "========================================"
    )

    print(
        "VERIFICATION SEARCH COMPLETE"
    )

    print(
        "========================================"
    )

    print(
        "Total articles collected:",
        len(related_articles)
    )


    # ==================================================
    # GET ORIGINAL DOMAIN
    # ==================================================

    original_domain = get_domain(
        original_article_url
    )


    # ==================================================
    # REMOVE DUPLICATES AND ORIGINAL SOURCES
    # ==================================================

    unique_articles = []

    seen_sources = set()

    seen_urls = set()


    for article in related_articles:

        source_data = article.get(
            "source",
            {}
        )


        if not isinstance(
            source_data,
            dict
        ):

            source_data = {}


        source_name = source_data.get(
            "name",
            "Unknown Source"
        )


        article_url = str(
            article.get(
                "url",
                ""
            )
        ).strip()


        normalized_source = normalize_source(
            source_name
        )


        normalized_url = article_url.lower()


        # ==================================================
        # REMOVE EXACT ORIGINAL ARTICLE
        # ==================================================

        if (

            original_article_url

            and normalized_url

            and normalized_url
            ==
            original_article_url
            .strip()
            .lower()

        ):

            print(
                "Ignoring original article:"
            )

            print(
                source_name
            )

            continue


        # ==================================================
        # GET CANDIDATE DOMAIN
        # ==================================================

        article_domain = get_domain(
            article_url
        )


        # ==================================================
        # REMOVE SAME PUBLISHER
        # ==================================================

        if (

            original_domain

            and article_domain

            and (

                article_domain
                == original_domain

                or article_domain.endswith(
                    "." + original_domain
                )

                or original_domain.endswith(
                    "." + article_domain
                )

            )

        ):

            print(
                "Ignoring same publisher:"
            )

            print(
                source_name
            )

            continue


        # ==================================================
        # REMOVE DUPLICATE URL
        # ==================================================

        if (

            normalized_url

            and normalized_url
            in seen_urls

        ):

            continue


        # ==================================================
        # REMOVE DUPLICATE PUBLISHER
        # ==================================================

        if (

            normalized_source

            and normalized_source
            in seen_sources

        ):

            continue


        if normalized_url:

            seen_urls.add(
                normalized_url
            )


        if normalized_source:

            seen_sources.add(
                normalized_source
            )


        unique_articles.append(
            article
        )


    related_articles = unique_articles


    print()

    print(
        "Independent sources after filtering:",
        len(related_articles)
    )


    # ==================================================
    # SHOW FOUND SOURCES
    # ==================================================

    if related_articles:

        print()

        print(
            "INDEPENDENT EVIDENCE SOURCES"
        )

        print(
            "========================================"
        )


        for index, article in enumerate(
            related_articles,
            start=1
        ):

            source_data = article.get(
                "source",
                {}
            )


            if not isinstance(
                source_data,
                dict
            ):

                source_data = {}


            source_name = source_data.get(
                "name",
                "Unknown Source"
            )


            article_title = article.get(
                "title",
                ""
            )


            article_url = article.get(
                "url",
                ""
            )


            search_engine = article.get(
                "search_engine",
                "Unknown"
            )


            print()

            print(
                f"Source {index}:"
            )

            print(
                "Publisher:",
                source_name
            )

            print(
                "Search Engine:",
                search_engine
            )

            print(
                "Title:",
                article_title
            )

            print(
                "URL:",
                article_url
            )


    else:

        print()

        print(
            "No independent sources found."
        )


    # ==================================================
    # CONTRADICTION INDICATORS
    # ==================================================

    contradiction_indicators = [

        "false",
        "fake",
        "hoax",
        "debunked",
        "misleading",
        "fabricated",
        "not true",
        "incorrect",
        "no evidence",
        "fact check",
        "fact-check",
        "untrue",
        "disinformation",
        "misinformation",
        "denied",
        "denies",
        "denial",
        "refutes",
        "refuted",
        "rejects",
        "rejected",
        "did not happen",
        "never happened",
        "no such",
        "rumour",
        "rumor"

    ]


    # ==================================================
    # SUPPORT INDICATORS
    # ==================================================

    support_indicators = [

        "confirmed",
        "confirm",
        "according to",
        "reported",
        "reports",
        "officials said",
        "official statement",
        "statement",
        "announced",
        "announces",
        "revealed",
        "verified",
        "evidence",
        "according"

    ]


    # ==================================================
    # ANALYZE EACH INDEPENDENT SOURCE
    # ==================================================

    for article in related_articles:

        article_title = article.get(
            "title",
            ""
        )


        description = article.get(
            "description",
            ""
        )


        content = article.get(
            "content",
            ""
        )


        source_data = article.get(
            "source",
            {}
        )


        if not isinstance(
            source_data,
            dict
        ):

            source_data = {}


        source_name = source_data.get(
            "name",
            "Unknown Source"
        )


        article_url = article.get(
            "url",
            ""
        )


        if not article_title:

            continue


        # ==================================================
        # TITLE SIMILARITY
        # ==================================================

        similarity = title_similarity(
            title,
            article_title
        )


        # ==================================================
        # KEYWORD SIMILARITY
        # ==================================================

        keyword_score = keyword_similarity(
            title,
            article_title
        )


        # ==================================================
        # COMBINED MATCH SCORE
        # ==================================================

        match_score = (

            similarity * 0.60

        ) + (

            keyword_score * 0.40

        )


        # ==================================================
        # SOURCE TEXT
        # ==================================================

        source_text = (

            article_title
            + " "
            + description
            + " "
            + content

        ).lower()


        # ==================================================
        # CONTRADICTION CHECK
        # ==================================================

        contradiction_found = any(

            indicator in source_text

            for indicator
            in contradiction_indicators

        )


        # ==================================================
        # SUPPORT CHECK
        # ==================================================

        support_found = any(

            indicator in source_text

            for indicator
            in support_indicators

        )


        # ==================================================
        # STRONG MATCH
        # ==================================================

        if match_score >= 0.70:

            if contradiction_found:

                contradicting_sources.append({

                    "name": source_name,

                    "title": article_title,

                    "url": article_url,

                    "similarity": round(
                        match_score * 100,
                        2
                    )

                })

            else:

                supporting_sources.append({

                    "name": source_name,

                    "title": article_title,

                    "url": article_url,

                    "similarity": round(
                        match_score * 100,
                        2
                    )

                })


        # ==================================================
        # MEDIUM MATCH
        # ==================================================

        elif match_score >= 0.45:

            if contradiction_found:

                contradicting_sources.append({

                    "name": source_name,

                    "title": article_title,

                    "url": article_url,

                    "similarity": round(
                        match_score * 100,
                        2
                    )

                })

            elif support_found:

                supporting_sources.append({

                    "name": source_name,

                    "title": article_title,

                    "url": article_url,

                    "similarity": round(
                        match_score * 100,
                        2
                    )

                })

            else:

                unclear_sources.append({

                    "name": source_name,

                    "title": article_title,

                    "url": article_url,

                    "similarity": round(
                        match_score * 100,
                        2
                    )

                })


        # ==================================================
        # WEAK MATCH
        # ==================================================

        else:

            unclear_sources.append({

                "name": source_name,

                "title": article_title,

                "url": article_url,

                "similarity": round(
                    match_score * 100,
                    2
                )

            })


    # ==================================================
    # COUNTS
    # ==================================================

    supporting_count = len(
        supporting_sources
    )


    contradicting_count = len(
        contradicting_sources
    )


    unclear_count = len(
        unclear_sources
    )


    independent_source_count = len(
        related_articles
    )


    # ==================================================
    # START NEUTRAL
    # ==================================================

    verification_score = 50.0


    # ==================================================
    # SUPPORTING SOURCES
    # ==================================================

    if supporting_count > 0:

        for source in supporting_sources:

            similarity = source[
                "similarity"
            ]


            contribution = (

                (similarity / 100)
                * 12

            )


            verification_score += (
                contribution
            )


    # ==================================================
    # CONTRADICTING SOURCES
    # ==================================================

    if contradicting_count > 0:

        for source in contradicting_sources:

            similarity = source[
                "similarity"
            ]


            penalty = (

                (similarity / 100)
                * 20

            )


            verification_score -= (
                penalty
            )


    # ==================================================
    # EXTRA SUPPORTING SOURCES
    # ==================================================

    if supporting_count >= 2:

        extra_sources = (
            supporting_count - 1
        )


        verification_score += (
            extra_sources * 4
        )


    # ==================================================
    # EXTRA CONTRADICTING SOURCES
    # ==================================================

    if contradicting_count >= 2:

        extra_sources = (
            contradicting_count - 1
        )


        verification_score -= (
            extra_sources * 6
        )


    # ==================================================
    # NO EVIDENCE
    # ==================================================

    if (

        supporting_count == 0

        and contradicting_count == 0

    ):

        verification_score = 50


    # ==================================================
    # MULTIPLE SUPPORTING SOURCES
    # ==================================================

    if (

        supporting_count >= 2

        and contradicting_count == 0

    ):

        verification_score += 5


    # ==================================================
    # MULTIPLE CONTRADICTING SOURCES
    # ==================================================

    elif (

        contradicting_count >= 2

        and supporting_count == 0

    ):

        verification_score -= 5


    # ==================================================
    # MIXED EVIDENCE
    # ==================================================

    elif (

        supporting_count > 0

        and contradicting_count > 0

    ):

        verification_score = (

            verification_score * 0.70

        ) + (

            50 * 0.30

        )


    # ==================================================
    # ONLY ONE SUPPORTING SOURCE
    # ==================================================

    if (

        independent_source_count == 1

        and supporting_count == 1

    ):

        verification_score = (

            verification_score * 0.85

        ) + (

            50 * 0.15

        )


    # ==================================================
    # NO INDEPENDENT SOURCES
    # ==================================================

    if independent_source_count == 0:

        verification_score = 50


    # ==================================================
    # LIMIT SCORE
    # ==================================================

    verification_score = max(

        0,

        min(

            100,

            verification_score

        )

    )


    # ==================================================
    # GEMINI VERIFICATION
    # ==================================================

    print()

    print(
        "========================================"
    )

    print(
        "STARTING GEMINI EVIDENCE ANALYSIS"
    )

    print(
        "========================================"
    )


    if GEMINI_AVAILABLE and verify_with_gemini:

        try:

            gemini_result = verify_with_gemini(

                title,

                article_text,

                related_articles

            )


            if gemini_result:

                print(
                    "Gemini status:",
                    gemini_result.get(
                        "status"
                    )
                )


                print(
                    "Gemini verdict:",
                    gemini_result.get(
                        "verdict"
                    )
                )


                print(
                    "Gemini confidence:",
                    gemini_result.get(
                        "confidence"
                    )
                )


                # ==================================================
                # CONVERT GEMINI RESULT
                # INTO REAL-NEWS SCORE
                # ==================================================

                gemini_verdict = str(

                    gemini_result.get(
                        "verdict",
                        "UNCERTAIN"
                    )

                ).upper()


                try:

                    gemini_confidence = float(

                        gemini_result.get(
                            "confidence",
                            50
                        )

                    )

                except Exception:

                    gemini_confidence = 50


                gemini_confidence = max(

                    0,

                    min(

                        100,

                        gemini_confidence

                    )

                )


                if gemini_verdict == "REAL":

                    gemini_real_score = (
                        gemini_confidence
                    )


                elif gemini_verdict == "FAKE":

                    gemini_real_score = (

                        100
                        -
                        gemini_confidence

                    )


                else:

                    gemini_real_score = 50


                # ==================================================
                # COMBINE TRADITIONAL SOURCE
                # WITH GEMINI
                #
                # Traditional (keyword-based) sources = 15%
                # Gemini (evidence-grounded reasoning) = 85%
                #
                # The keyword-based score only checks whether
                # words like "denied"/"confirmed" appear
                # anywhere in the evidence text, regardless of
                # what they're actually describing. Gemini
                # reasons over the full evidence and article
                # text together, so it is a meaningfully more
                # reliable signal and is weighted accordingly.
                # ==================================================

                verification_score = (

                    verification_score * 0.15

                ) + (

                    gemini_real_score * 0.85

                )


                verification_score = max(

                    0,

                    min(

                        100,

                        verification_score

                    )

                )


                verification_score = round(

                    verification_score,

                    2

                )


                gemini_result[
                    "real_news_score"
                ] = round(

                    gemini_real_score,

                    2

                )


                print()

                print(
                    "Gemini Real-News Score:",
                    round(
                        gemini_real_score,
                        2
                    )
                )


                print(
                    "Combined Verification Score:",
                    verification_score
                )


        except Exception as e:

            print(
                "Gemini verification error:",
                e
            )


            print(
                "Using traditional verification score."
            )


    else:

        print(
            "Gemini verifier is unavailable."
        )


        print(
            "Using traditional verification score."
        )


    # ==================================================
    # FINAL VERIFICATION INFORMATION
    # ==================================================

    print()

    print(
        "Supporting sources:",
        supporting_count
    )


    print(
        "Contradicting sources:",
        contradicting_count
    )


    print(
        "Unclear sources:",
        unclear_count
    )


    print(
        "Independent sources:",
        independent_source_count
    )


    print(
        "Final Verification Score:",
        round(
            verification_score,
            2
        )
    )


    print(
        "========================================"
    )


    print(
        "VERIFICATION COMPLETE"
    )


    print(
        "========================================"
    )


    return {

        "verification_score": round(
            verification_score,
            2
        ),

        "supporting": supporting_sources,

        "contradicting": contradicting_sources,

        "unclear": unclear_sources,

        "related_articles": related_articles,

        "gemini": gemini_result

    }


# ==================================================
# CALCULATE COMBINED RESULT
# ==================================================

def calculate_final_result(
    prediction,
    ml_confidence,
    verification_score
):

    # ==================================================
    # ML REAL POSSIBILITY
    # ==================================================

    if prediction == "REAL":

        ml_real_score = ml_confidence

    else:

        ml_real_score = (

            100
            -
            ml_confidence

        )


    # ==================================================
    # WEIGHTED RESULT
    #
    # ML = 20%
    # VERIFICATION = 80%
    # ==================================================

    final_score = (

        ml_real_score * 0.20

    ) + (

        verification_score * 0.80

    )


    final_score = round(
        final_score,
        2
    )


    # ==================================================
    # FINAL VERDICT
    # ==================================================

    if final_score >= 70:

        final_prediction = (
            "LIKELY REAL"
        )

    elif final_score <= 30:

        final_prediction = (
            "LIKELY FAKE"
        )

    else:

        final_prediction = (
            "UNCERTAIN"
        )


    return {

        "ml_real_score": round(
            ml_real_score,
            2
        ),

        "final_score": final_score,

        "final_prediction":
            final_prediction

    }


# ==================================================
# HOME PAGE
# ==================================================

@app.route("/")
def home():

    category = request.args.get(
        "category",
        "general"
    ).strip()


    try:

        # get_top_headlines() already returns a LIST of articles
        # (not a dict with an "articles" key), so use it directly.
        news = get_top_headlines(
            category
        )

        if not news:

            print(
                "News API Error: no articles returned for category:",
                category
            )


    except Exception as e:

        print(
            "News API Error:",
            e
        )

        news = []


    return render_template(
        "index.html",
        news=news,
        category=category
    )


# ==================================================
# SEARCH NEWS
# ==================================================

@app.route("/search")
def search():

    query = request.args.get(
        "q",
        ""
    ).strip()


    if not query:

        return render_template(
            "index.html",
            news=[],
            category="general"
        )


    try:

        # search_news() already returns a LIST of articles
        # (not a dict with an "articles" key), so use it directly.
        news = search_news(
            query
        )

        if not news:

            print(
                "Search API Error: no articles returned for query:",
                query
            )


    except Exception as e:

        print(
            "Search Error:",
            e
        )

        news = []


    return render_template(
        "index.html",
        news=news,
        category="search"
    )


# ==================================================
# NEWS ARTICLE PAGE
# ==================================================

@app.route(
    "/news",
    methods=["GET", "POST"]
)
def news_details():

    if request.method == "GET":

        url = request.args.get(
            "url",
            ""
        ).strip()

        title = request.args.get(
            "title",
            ""
        ).strip()

        text = request.args.get(
            "text",
            ""
        ).strip()

        content = request.args.get(
            "content",
            ""
        ).strip()

        source = request.args.get(
            "source",
            ""
        ).strip()

        source_url = request.args.get(
            "source_url",
            ""
        ).strip()

        image = request.args.get(
            "image",
            ""
        ).strip()


    else:

        url = request.form.get(
            "url",
            ""
        ).strip()

        title = request.form.get(
            "title",
            ""
        ).strip()

        image = request.form.get(
            "image",
            ""
        ).strip()

        text = request.form.get(
            "text",
            ""
        ).strip()

        content = request.form.get(
            "content",
            ""
        ).strip()

        source = request.form.get(
            "source",
            ""
        ).strip()

        source_url = request.form.get(
            "source_url",
            ""
        ).strip()


    return render_template(
        "news.html",
        title=title,
        text=text,
        content=content,
        source=source,
        source_url=source_url,
        url=url,
        image=image
    )


# ==================================================
# FAKE NEWS DETECTOR
# ==================================================

@app.route(
    "/detect",
    methods=["GET", "POST"]
)
def detect():

    prediction = None

    confidence = None

    error = None

    title = ""

    text = ""

    extracted_article = ""


    # ==================================================
    # VERIFICATION VARIABLES
    # ==================================================

    verification_score = None

    supporting_sources = []

    contradicting_sources = []

    unclear_sources = []

    related_articles = []

    gemini_result = None

    final_score = None

    final_prediction = None

    ml_real_score = None

    article_url = ""


    # ==================================================
    # GET REQUEST
    # ==================================================

    if request.method == "GET":

        title = request.args.get(
            "title",
            ""
        ).strip()


        text = request.args.get(
            "text",
            ""
        ).strip()


        article_url = request.args.get(
            "article_url",
            ""
        ).strip()


        # ==================================================
        # AUTOMATIC ARTICLE ANALYSIS
        # ==================================================

        if article_url and model is not None:

            print()

            print(
                "Downloading original article..."
            )


            print(
                "URL:",
                article_url
            )


            try:

                extracted_article = extract_article(
                    article_url
                )


            except Exception as e:

                print(
                    "Article extraction error:",
                    e
                )


                extracted_article = ""


            if extracted_article:

                print(
                    "ML analysis is using extracted article text."
                )


                print(
                    "Extracted characters:",
                    len(extracted_article)
                )


                combined_text = " ".join(

                    part

                    for part in [

                        title,

                        extracted_article

                    ]

                    if part

                )


            else:

                print(
                    "Full article extraction unavailable."
                )


                combined_text = " ".join(

                    part

                    for part in [

                        title,

                        text

                    ]

                    if part

                )


            # ==================================================
            # RUN ML MODEL
            # ==================================================

            if combined_text:

                try:

                    prediction = model.predict(
                        [combined_text]
                    )[0]


                    probabilities = model.predict_proba(
                        [combined_text]
                    )[0]


                    confidence = (
                        max(probabilities)
                        * 100
                    )


                    prediction = str(
                        prediction
                    ).upper()


                    print(
                        "Prediction:",
                        prediction
                    )


                    print(
                        "Confidence:",
                        round(
                            confidence,
                            2
                        ),
                        "%"
                    )


                except Exception as e:

                    print(
                        "Prediction Error:",
                        e
                    )


                    error = (
                        "Unable to analyze the news."
                    )


            # ==================================================
            # CROSS-SOURCE + GEMINI VERIFICATION
            # ==================================================

            if title:

                verification = verify_news(

                    title,

                    article_url,

                    extracted_article

                )


                verification_score = (
                    verification[
                        "verification_score"
                    ]
                )


                supporting_sources = (
                    verification[
                        "supporting"
                    ]
                )


                contradicting_sources = (
                    verification[
                        "contradicting"
                    ]
                )


                unclear_sources = (
                    verification[
                        "unclear"
                    ]
                )


                related_articles = (
                    verification[
                        "related_articles"
                    ]
                )


                gemini_result = (
                    verification[
                        "gemini"
                    ]
                )


            # ==================================================
            # FINAL COMBINED RESULT
            # ==================================================

            if (

                prediction is not None

                and confidence is not None

                and verification_score is not None

            ):

                final_result = calculate_final_result(

                    prediction,

                    confidence,

                    verification_score

                )


                ml_real_score = (
                    final_result[
                        "ml_real_score"
                    ]
                )


                final_score = (
                    final_result[
                        "final_score"
                    ]
                )


                final_prediction = (
                    final_result[
                        "final_prediction"
                    ]
                )


    # ==================================================
    # POST REQUEST
    # ==================================================

    elif request.method == "POST":

        title = request.form.get(
            "title",
            ""
        ).strip()


        text = request.form.get(
            "text",
            ""
        ).strip()


        article_url = request.form.get(
            "article_url",
            ""
        ).strip()


        # ==================================================
        # VALIDATION
        # ==================================================

        if (

            not title

            and not text

            and not article_url

        ):

            error = (
                "Please enter a news title "
                "or news article."
            )


        elif model is None:

            error = (
                "Fake news detection model "
                "is not available."
            )


        else:

            # ==================================================
            # ORIGINAL ARTICLE EXTRACTION
            # ==================================================

            if article_url:

                print()

                print(
                    "================================"
                )


                print(
                    "Downloading original article..."
                )


                print(
                    "Website URL:",
                    article_url
                )


                print(
                    "================================"
                )


                try:

                    extracted_article = extract_article(
                        article_url
                    )


                except Exception as e:

                    print(
                        "Article extraction error:",
                        e
                    )


                    extracted_article = ""


            # ==================================================
            # USE FULL ARTICLE
            # ==================================================

            if extracted_article:

                print(
                    "ML analysis is using extracted article text."
                )


                print(
                    "Extracted characters:",
                    len(extracted_article)
                )


                combined_text = " ".join(

                    part

                    for part in [

                        title,

                        extracted_article

                    ]

                    if part

                )


            # ==================================================
            # FALLBACK
            # ==================================================

            else:

                print(
                    "Full article extraction unavailable."
                )


                print(
                    "Using submitted article text."
                )


                combined_text = " ".join(

                    part

                    for part in [

                        title,

                        text

                    ]

                    if part

                )


                print(
                    "Submitted characters:",
                    len(text)
                )


            # ==================================================
            # RUN ML MODEL
            # ==================================================

            try:

                prediction = model.predict(
                    [combined_text]
                )[0]


                probabilities = model.predict_proba(
                    [combined_text]
                )[0]


                confidence = (
                    max(probabilities)
                    * 100
                )


                prediction = str(
                    prediction
                ).upper()


                print(
                    "Prediction:",
                    prediction
                )


                print(
                    "Confidence:",
                    round(
                        confidence,
                        2
                    ),
                    "%"
                )


            except Exception as e:

                print(
                    "Prediction Error:",
                    e
                )


                error = (
                    "Unable to analyze the news."
                )


            # ==================================================
            # CROSS-SOURCE + GEMINI VERIFICATION
            # ==================================================

            if title:

                verification = verify_news(

                    title,

                    article_url,

                    extracted_article

                )


                verification_score = (
                    verification[
                        "verification_score"
                    ]
                )


                supporting_sources = (
                    verification[
                        "supporting"
                    ]
                )


                contradicting_sources = (
                    verification[
                        "contradicting"
                    ]
                )


                unclear_sources = (
                    verification[
                        "unclear"
                    ]
                )


                related_articles = (
                    verification[
                        "related_articles"
                    ]
                )


                gemini_result = (
                    verification[
                        "gemini"
                    ]
                )


            # ==================================================
            # FINAL COMBINED RESULT
            # ==================================================

            if (

                prediction is not None

                and confidence is not None

                and verification_score is not None

            ):

                final_result = calculate_final_result(

                    prediction,

                    confidence,

                    verification_score

                )


                ml_real_score = (
                    final_result[
                        "ml_real_score"
                    ]
                )


                final_score = (
                    final_result[
                        "final_score"
                    ]
                )


                final_prediction = (
                    final_result[
                        "final_prediction"
                    ]
                )


    # ==================================================
    # SEND RESULT TO PAGE
    # ==================================================

    return render_template(

        "detect.html",

        prediction=prediction,

        confidence=confidence,

        error=error,

        title=title,

        text=text,

        extracted_article=extracted_article,

        article_url=article_url,

        verification_score=verification_score,

        supporting_sources=supporting_sources,

        contradicting_sources=contradicting_sources,

        unclear_sources=unclear_sources,

        related_articles=related_articles,

        gemini_result=gemini_result,

        ml_real_score=ml_real_score,

        final_score=final_score,

        final_prediction=final_prediction

    )


# ==================================================
# FAKE NEWS DETECTION API
# ==================================================

@app.route(
    "/api/detect",
    methods=["POST"]
)
def api_detect():

    if model is None:

        return {

            "success": False,

            "error": (
                "Fake News Detection Model "
                "is not available."
            )

        }, 500


    data = request.get_json()


    if not data:

        return {

            "success": False,

            "error": "No data received."

        }, 400


    title = str(
        data.get(
            "title",
            ""
        )
    ).strip()


    text = str(
        data.get(
            "text",
            ""
        )
    ).strip()


    article_url = str(
        data.get(
            "article_url",
            ""
        )
    ).strip()


    if not title and not text:

        return {

            "success": False,

            "error": (
                "Please provide a title "
                "or article text."
            )

        }, 400


    # ==================================================
    # ARTICLE EXTRACTION
    # ==================================================

    extracted_article = ""


    if article_url:

        try:

            print()

            print(
                "Downloading original article for API..."
            )


            print(
                "URL:",
                article_url
            )


            extracted_article = extract_article(
                article_url
            )


        except Exception as e:

            print(
                "API article extraction error:",
                e
            )


            extracted_article = ""


    # ==================================================
    # CHOOSE BEST TEXT
    # ==================================================

    analysis_text = (

        extracted_article

        if extracted_article

        else text

    )


    combined_text = " ".join(

        part

        for part in [

            title,

            analysis_text

        ]

        if part

    )


    try:

        # ==================================================
        # ML ANALYSIS
        # ==================================================

        prediction = model.predict(
            [combined_text]
        )[0]


        probabilities = model.predict_proba(
            [combined_text]
        )[0]


        confidence = (
            max(probabilities)
            * 100
        )


        prediction = str(
            prediction
        ).upper()


        # ==================================================
        # VERIFICATION
        # ==================================================

        verification = verify_news(

            title,

            article_url,

            analysis_text

        )


        verification_score = (
            verification[
                "verification_score"
            ]
        )


        # ==================================================
        # FINAL RESULT
        # ==================================================

        final_result = calculate_final_result(

            prediction,

            confidence,

            verification_score

        )


        return {

            "success": True,

            "prediction": prediction,

            "confidence": round(
                confidence,
                2
            ),

            "ml_real_score": (
                final_result[
                    "ml_real_score"
                ]
            ),

            "verification_score": (
                verification_score
            ),

            "final_score": (
                final_result[
                    "final_score"
                ]
            ),

            "final_prediction": (
                final_result[
                    "final_prediction"
                ]
            ),

            "supporting_sources": (
                verification[
                    "supporting"
                ]
            ),

            "contradicting_sources": (
                verification[
                    "contradicting"
                ]
            ),

            "unclear_sources": (
                verification[
                    "unclear"
                ]
            ),

            "related_sources_count": len(

                verification[
                    "related_articles"
                ]

            ),

            "related_sources": (
                verification[
                    "related_articles"
                ]
            ),

            "gemini": (
                verification[
                    "gemini"
                ]
            )

        }


    except Exception as e:

        print(
            "API detection error:",
            e
        )


        return {

            "success": False,

            "error": str(e)

        }, 500


# ==================================================
# RUN APPLICATION
# ==================================================

if __name__ == "__main__":

    app.run(

        debug=True,

        host="127.0.0.1",

        port=5000

    )