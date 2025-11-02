from sklearn.ensemble import RandomForestClassifier as SKRandomForest
from sklearn.model_selection import train_test_split
from sklearn.metrics import classification_report, accuracy_score
import numpy as np

class RandomForestWrapper:
    def __init__(self, n_estimators=100, random_state=42):
        print("Initializing Random Forest Classifier...")
        self.model = SKRandomForest(
            n_estimators=n_estimators,
            random_state=random_state,
            max_depth=10,
            n_jobs=-1
        )

    def preprocess_features(self, features):
        """
        Converts list of dicts -> 2D numeric array
        """
        if not features:
            return np.empty((0, 6))
        keys = list(features[0].keys())
        X = np.array([[f[k] for k in keys] for f in features])
        return X, keys

    def encode_labels(self, labels):
        """
        Encodes categorical labels to numeric values for model training.
        """
        label_map = {"homogeneous": 0, "predictable": 1, "chaotic": 2}
        y = np.array([label_map.get(l, -1) for l in labels])
        return y, label_map

    def train(self, features, labels):
        """
        Trains the Random Forest classifier using extracted features.
        """
        X, _ = self.preprocess_features(features)
        y, label_map = self.encode_labels(labels)

        if len(X) == 0:
            print("No data to train on!")
            return

        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=0.2, random_state=42
        )

        print(f"Training Random Forest on {len(X_train)} samples...")
        self.model.fit(X_train, y_train)

        y_pred = self.model.predict(X_test)
        acc = accuracy_score(y_test, y_pred)
        print(f"Training complete. Accuracy: {acc:.4f}")
        print("Classification report:")
        print(classification_report(y_test, y_pred, target_names=label_map.keys()))

    def predict(self, features):
        """
        Predicts the class of each parent block.
        """
        X, keys = self.preprocess_features(features)
        y_pred = self.model.predict(X)
        reverse_map = {0: "homogeneous", 1: "predictable", 2: "chaotic"}
        return [reverse_map[int(p)] for p in y_pred]
