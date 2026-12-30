"""
Unfitted scikit-learn preprocessing blueprint for Stage 3+ ML training.
All scalers and encoders MUST be fitted strictly on training splits only.
"""
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, OrdinalEncoder, RobustScaler


NUMERIC_FEATURES = [
    "log1p_views",
    "log1p_likes",
    "log1p_comments",
    "video_age_days",
    "duration_seconds",
    "title_length",
    "word_count",
]

CATEGORICAL_DOMAIN_FEATURES = ["domain"]

ORDINAL_TIER_FEATURES = ["subscriber_tier"]
TIER_ORDER = [["4,001-9,999", "10,000-49,999", "50,000-249,999", "250,000-999,999", "1,000,000+"]]


def build_unfitted_preprocessor() -> ColumnTransformer:
    """Return an unfitted ColumnTransformer to be fitted on training data only."""
    numeric_pipe = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", RobustScaler()),
    ])
    domain_pipe = Pipeline([
        ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
    ])
    tier_pipe = Pipeline([
        ("ordinal", OrdinalEncoder(categories=TIER_ORDER, handle_unknown="use_encoded_value", unknown_value=-1)),
    ])
    return ColumnTransformer(
        transformers=[
            ("num", numeric_pipe, NUMERIC_FEATURES),
            ("dom", domain_pipe, CATEGORICAL_DOMAIN_FEATURES),
            ("tier", tier_pipe, ORDINAL_TIER_FEATURES),
        ],
        remainder="drop",
    )
