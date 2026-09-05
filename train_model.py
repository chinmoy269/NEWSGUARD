import os
import re
import pandas as pd
import joblib

from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline, FeatureUnion
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report


# ============================================================
# PATHS
# ============================================================

BASE_DIR = os.path.dirname(
    os.path.abspath(__file__)
)

FAKE_PATH = os.path.join(
    BASE_DIR,
    "data",
    "Fake.csv"
)

TRUE_PATH = os.path.join(
    BASE_DIR,
    "data",
    "True.csv"
)

MODEL_DIR = os.path.join(
    BASE_DIR,
    "ml"
)

MODEL_PATH = os.path.join(
    MODEL_DIR,
    "fake_news_model.pkl"
)


# ============================================================
# START
# ============================================================

print()
print("==========================================")
print("       NEWSGUARD MODEL TRAINING")
print("==========================================")
print()


# ============================================================
# CHECK FILES
# ============================================================

if not os.path.exists(FAKE_PATH):

    print("ERROR: Fake.csv was not found.")

    print()
    print("Expected location:")
    print(FAKE_PATH)

    raise SystemExit


if not os.path.exists(TRUE_PATH):

    print("ERROR: True.csv was not found.")

    print()
    print("Expected location:")
    print(TRUE_PATH)

    raise SystemExit


print("Fake.csv found:")
print(FAKE_PATH)

print()

print("True.csv found:")
print(TRUE_PATH)

print()


# ============================================================
# LOAD FAKE DATA
# ============================================================

print("Loading Fake.csv...")

try:

    fake_df = pd.read_csv(
        FAKE_PATH
    )

except Exception as e:

    print()
    print("ERROR reading Fake.csv:")
    print(e)

    raise SystemExit


print(
    "Fake articles:",
    len(fake_df)
)

print()


# ============================================================
# LOAD TRUE DATA
# ============================================================

print("Loading True.csv...")

try:

    true_df = pd.read_csv(
        TRUE_PATH
    )

except Exception as e:

    print()
    print("ERROR reading True.csv:")
    print(e)

    raise SystemExit


print(
    "Real articles:",
    len(true_df)
)

print()


# ============================================================
# ADD LABELS
# ============================================================

fake_df["label"] = "FAKE"

true_df["label"] = "REAL"


# ============================================================
# COMBINE DATASETS
# ============================================================

df = pd.concat(
    [
        fake_df,
        true_df
    ],
    ignore_index=True
)


print(
    "Total articles:",
    len(df)
)

print()


# ============================================================
# SHOW COLUMNS
# ============================================================

print("Columns found:")

for column in df.columns:

    print(
        " -",
        column
    )

print()


# ============================================================
# NORMALIZE COLUMN NAMES
# ============================================================

df.columns = [

    str(column)
    .strip()
    .lower()

    for column in df.columns

]


# ============================================================
# FIND TITLE COLUMN
# ============================================================

title_column = None

possible_title_columns = [

    "title",
    "headline",
    "heading"

]


for column in possible_title_columns:

    if column in df.columns:

        title_column = column

        break


# ============================================================
# FIND TEXT COLUMN
# ============================================================

text_column = None

possible_text_columns = [

    "text",
    "content",
    "article",
    "body",
    "description",
    "news"

]


for column in possible_text_columns:

    if column in df.columns:

        text_column = column

        break


# ============================================================
# CHECK TEXT COLUMNS
# ============================================================

if title_column is None and text_column is None:

    print(
        "ERROR: Could not find a title or text column."
    )

    print()

    print(
        "Available columns:"
    )

    print(
        list(df.columns)
    )

    raise SystemExit


print(
    "Title column:",
    title_column
)

print(
    "Text column:",
    text_column
)

print()


# ============================================================
# CLEAN TEXT
# ============================================================

def clean_text(value):

    if pd.isna(value):

        return ""

    value = str(value)

    value = re.sub(
        r"\s+",
        " ",
        value
    )

    return value.strip()


# ============================================================
# BUILD ARTICLE TEXT
# ============================================================

def build_article(row):

    parts = []


    # ----------------------------------------
    # TITLE
    # ----------------------------------------

    if title_column:

        title = clean_text(
            row[title_column]
        )

        if title:

            parts.append(
                title
            )


    # ----------------------------------------
    # TEXT
    # ----------------------------------------

    if text_column:

        text = clean_text(
            row[text_column]
        )

        if text:

            parts.append(
                text
            )


    return " ".join(
        parts
    )


# ============================================================
# CREATE COMBINED TEXT
# ============================================================

df["combined_text"] = df.apply(
    build_article,
    axis=1
)


# ============================================================
# REMOVE EMPTY ARTICLES
# ============================================================

df = df[
    df["combined_text"].str.len() > 20
].copy()


print(
    "Usable articles:",
    len(df)
)

print()


# ============================================================
# CLASS DISTRIBUTION
# ============================================================

print(
    "Class distribution:"
)

print(
    df["label"].value_counts()
)

print()


# ============================================================
# CHECK CLASSES
# ============================================================

if df["label"].nunique() < 2:

    print(
        "ERROR: Both FAKE and REAL classes are required."
    )

    raise SystemExit


# ============================================================
# FEATURES
# ============================================================

X = df[
    "combined_text"
]


# ============================================================
# LABELS
# ============================================================

y = df[
    "label"
]


# ============================================================
# TRAIN / TEST SPLIT
# ============================================================

X_train, X_test, y_train, y_test = train_test_split(

    X,

    y,

    test_size=0.20,

    random_state=42,

    stratify=y

)


print(
    "Training articles:",
    len(X_train)
)

print(
    "Testing articles:",
    len(X_test)
)

print()


# ============================================================
# WORD-LEVEL TF-IDF
# ============================================================

word_vectorizer = TfidfVectorizer(

    lowercase=True,

    strip_accents="unicode",

    sublinear_tf=True,

    max_features=100000,

    ngram_range=(1, 2),

    min_df=2,

    max_df=0.95

)


# ============================================================
# CHARACTER-LEVEL TF-IDF
# ============================================================

char_vectorizer = TfidfVectorizer(

    analyzer="char",

    lowercase=True,

    sublinear_tf=True,

    max_features=50000,

    ngram_range=(3, 5),

    min_df=2,

    max_df=0.98

)


# ============================================================
# COMBINE FEATURES
# ============================================================

features = FeatureUnion(

    [

        (
            "word_features",
            word_vectorizer
        ),

        (
            "character_features",
            char_vectorizer
        )

    ]

)


# ============================================================
# LOGISTIC REGRESSION
# ============================================================

classifier = LogisticRegression(

    max_iter=2000,

    class_weight="balanced",

    C=2.0,

    solver="liblinear"

)


# ============================================================
# MODEL PIPELINE
# ============================================================

model = Pipeline(

    [

        (
            "features",
            features
        ),

        (
            "classifier",
            classifier
        )

    ]

)


# ============================================================
# TRAIN MODEL
# ============================================================

print(
    "=========================================="
)

print(
    "TRAINING MODEL"
)

print(
    "=========================================="
)

print()

print(
    "Please wait..."
)

print()


model.fit(
    X_train,
    y_train
)


print(
    "Training completed."
)

print()


# ============================================================
# PREDICTIONS
# ============================================================

predictions = model.predict(
    X_test
)


# ============================================================
# ACCURACY
# ============================================================

accuracy = accuracy_score(

    y_test,

    predictions

)


# ============================================================
# RESULTS
# ============================================================

print(
    "=========================================="
)

print(
    "MODEL EVALUATION"
)

print(
    "=========================================="
)

print()


print(
    "Accuracy:",
    round(
        accuracy * 100,
        2
    ),
    "%"
)

print()


print(
    "Classification Report:"
)

print()

print(
    classification_report(
        y_test,
        predictions
    )
)


# ============================================================
# SAVE MODEL
# ============================================================

os.makedirs(
    MODEL_DIR,
    exist_ok=True
)


joblib.dump(
    model,
    MODEL_PATH
)


# ============================================================
# FINISHED
# ============================================================

print()

print(
    "=========================================="
)

print(
    "MODEL SAVED SUCCESSFULLY"
)

print(
    "=========================================="
)

print()

print(
    "Model location:"
)

print(
    MODEL_PATH
)

print()

print(
    "NewsGuard training completed."
)

print()