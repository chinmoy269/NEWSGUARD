
import requests
import trafilatura
from bs4 import BeautifulSoup


def extract_article(url):

    if not url:
        print("No article URL provided.")
        return ""


    print()
    print("==========================================")
    print("Downloading original article...")
    print("URL:", url)
    print("==========================================")


    try:

        # ==========================================
        # DOWNLOAD WEBSITE
        # ==========================================

        response = requests.get(

            url,

            timeout=20,

            headers={

                "User-Agent": (
                    "Mozilla/5.0 "
                    "(Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 "
                    "(KHTML, like Gecko) "
                    "Chrome/151.0.0.0 "
                    "Safari/537.36"
                ),

                "Accept": (
                    "text/html,"
                    "application/xhtml+xml,"
                    "application/xml;q=0.9,"
                    "image/avif,"
                    "image/webp,"
                    "*/*;q=0.8"
                ),

                "Accept-Language":
                    "en-US,en;q=0.9"

            }

        )


        print(
            "Website response:",
            response.status_code
        )


        # ==========================================
        # CHECK RESPONSE
        # ==========================================

        if response.status_code != 200:

            print(
                "Could not access original article."
            )

            return ""


        html = response.text


        if not html:

            print(
                "Website returned empty HTML."
            )

            return ""


        print(
            "Website HTML downloaded successfully."
        )


        # ==========================================
        # METHOD 1
        # TRAFILATURA
        # ==========================================

        print()
        print(
            "Trying article extraction method 1..."
        )


        article_text = trafilatura.extract(

            html,

            include_comments=False,

            include_tables=False,

            include_links=False,

            favor_precision=True

        )


        if article_text:

            article_text = article_text.strip()


            if len(article_text) >= 500:

                print(
                    "Trafilatura extraction successful."
                )

                print(
                    "Characters extracted:",
                    len(article_text)
                )

                return article_text


            print(
                "Trafilatura returned a short article."
            )


        else:

            print(
                "Trafilatura could not extract the article."
            )


        # ==========================================
        # METHOD 2
        # TRAFILATURA - RECALL
        # ==========================================

        print()
        print(
            "Trying article extraction method 2..."
        )


        article_text = trafilatura.extract(

            html,

            include_comments=False,

            include_tables=False,

            include_links=False,

            favor_recall=True

        )


        if article_text:

            article_text = article_text.strip()


            if len(article_text) >= 500:

                print(
                    "Trafilatura recall extraction successful."
                )

                print(
                    "Characters extracted:",
                    len(article_text)
                )

                return article_text


        # ==========================================
        # METHOD 3
        # BEAUTIFULSOUP FALLBACK
        # ==========================================

        print()
        print(
            "Trying article extraction method 3..."
        )


        soup = BeautifulSoup(
            html,
            "html.parser"
        )


        # ------------------------------------------
        # REMOVE UNWANTED ELEMENTS
        # ------------------------------------------

        unwanted_tags = [

            "script",
            "style",
            "noscript",
            "iframe",
            "svg",
            "nav",
            "footer",
            "header",
            "form",
            "aside"

        ]


        for tag_name in unwanted_tags:

            for tag in soup.find_all(tag_name):

                tag.decompose()


        # ------------------------------------------
        # LOOK FOR ARTICLE TAG
        # ------------------------------------------

        article = soup.find(
            "article"
        )


        if article:

            paragraphs = article.find_all(
                "p"
            )

        else:

            paragraphs = soup.find_all(
                "p"
            )


        # ------------------------------------------
        # COLLECT PARAGRAPHS
        # ------------------------------------------

        paragraphs_text = []


        for paragraph in paragraphs:

            text = paragraph.get_text(
                " ",
                strip=True
            )


            if not text:

                continue


            # Ignore extremely short pieces
            if len(text) < 30:

                continue


            paragraphs_text.append(
                text
            )


        # ------------------------------------------
        # COMBINE PARAGRAPHS
        # ------------------------------------------

        if paragraphs_text:

            article_text = "\n\n".join(
                paragraphs_text
            ).strip()


            if len(article_text) >= 500:

                print(
                    "BeautifulSoup extraction successful."
                )

                print(
                    "Characters extracted:",
                    len(article_text)
                )

                return article_text


        # ==========================================
        # NOTHING WORKED
        # ==========================================

        print()
        print(
            "=========================================="
        )

        print(
            "Full article extraction failed."
        )

        print(
            "=========================================="
        )

        return ""


    # ==========================================
    # REQUEST ERROR
    # ==========================================

    except requests.RequestException as e:

        print()
        print(
            "Website request error:",
            e
        )

        return ""


    # ==========================================
    # GENERAL ERROR
    # ==========================================

    except Exception as e:

        print()
        print(
            "Article extraction error:",
            e
        )

        return ""

