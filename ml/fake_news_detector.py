import os
import pandas as pd
import joblib

from sklearn.model_selection import train_test_split
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix


# ============================================================
# PATHS
# ============================================================

BASE_DIR = os.path.dirname(
    os.path.dirname(
        os.path.abspath(__file__)
    )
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

MODEL_PATH = os.path.join(
    os.path.dirname(
        os.path.abspath(__file__)
    ),
    "fake_news_model.pkl"
)


# ============================================================
# LOAD DATASET
# ============================================================

print("\n========================================")
print("FAKE NEWS DETECTOR - MODEL TRAINING")
print("========================================")

print("\nLoading datasets...")

fake_df = pd.read_csv(FAKE_PATH)
true_df = pd.read_csv(TRUE_PATH)

print("Fake news rows:", len(fake_df))
print("Real news rows:", len(true_df))


# ============================================================
# ADD LABELS
# ============================================================

fake_df["label"] = 0
true_df["label"] = 1


# ============================================================
# COMBINE DATA
# ============================================================

df = pd.concat(
    [fake_df, true_df],
    ignore_index=True
)


# ============================================================
# CREATE TEXT FIELD
# ============================================================

df["title"] = df["title"].fillna("")
df["text"] = df["text"].fillna("")

df["content"] = (
    df["title"].astype(str)
    + " "
    + df["text"].astype(str)
)


# ============================================================
# REMOVE EMPTY ARTICLES
# ============================================================

df["content"] = df["content"].str.strip()

df = df[
    df["content"].str.len() > 0
]


# ============================================================
# REMOVE DUPLICATES
# ============================================================

before_duplicates = len(df)

df = df.drop_duplicates(
    subset=["content"]
)

after_duplicates = len(df)

print(
    "Duplicate rows removed:",
    before_duplicates - after_duplicates
)

print(
    "Total rows after cleaning:",
    len(df)
)


# ============================================================
# FEATURES AND LABEL
# ============================================================

X = df["content"]
y = df["label"]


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


print("\nTraining samples:", len(X_train))
print("Testing samples:", len(X_test))


# ============================================================
# MACHINE LEARNING PIPELINE
# ============================================================

print("\nCreating TF-IDF + Logistic Regression model...")

model = Pipeline([
    (
        "tfidf",
        TfidfVectorizer(
            stop_words="english",
            max_features=50000,
            ngram_range=(1, 2),
            sublinear_tf=True
        )
    ),

    (
        "classifier",
        LogisticRegression(
            max_iter=1000
        )
    )
])


# ============================================================
# TRAIN MODEL
# ============================================================

print("\nTraining model...")

model.fit(
    X_train,
    y_train
)

print("Training completed.")


# ============================================================
# TEST MODEL
# ============================================================

print("\nEvaluating model...")

y_pred = model.predict(X_test)

accuracy = accuracy_score(
    y_test,
    y_pred
)

print("\n========================================")
print("MODEL ACCURACY")
print("========================================")

print(
    f"Accuracy: {accuracy * 100:.2f}%"
)


print("\n========================================")
print("CLASSIFICATION REPORT")
print("========================================")

print(
    classification_report(
        y_test,
        y_pred,
        target_names=[
            "FAKE",
            "REAL"
        ]
    )
)


print("\n========================================")
print("CONFUSION MATRIX")
print("========================================")

print(
    confusion_matrix(
        y_test,
        y_pred
    )
)


# ============================================================
# SAVE MODEL
# ============================================================

print("\nSaving model...")

joblib.dump(
    model,
    MODEL_PATH
)

print("\n========================================")
print("MODEL SAVED SUCCESSFULLY")
print("========================================")

print(
    "Model path:",
    MODEL_PATH
)

print(
    "Model size:",
    round(
        os.path.getsize(MODEL_PATH) / (1024 * 1024),
        2
    ),
    "MB"
)

print("\nTraining finished.")