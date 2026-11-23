import numpy as np
import pandas as pd

from sklearn.model_selection import train_test_split
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, r2_score

# 1. Create a student study-hours dataset
data = {
    "study_hours": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12],
    "marks": [35, 41, 44, 52, 54, 61, 63, 71, 73, 80, 84, 89]
}

df = pd.DataFrame(data)

print("\n1. Student Dataset")
print(df)

# 2. Pandas data analysis
print("\n2. Dataset Statistics")
print(df.describe())

print("\nAverage Marks:", df["marks"].mean())
print("Maximum Marks:", df["marks"].max())
print("Minimum Marks:", df["marks"].min())

# 3. NumPy numerical operations
marks_array = np.array(df["marks"])

print("\n3. NumPy Analysis")
print("Mean:", np.mean(marks_array))
print("Median:", np.median(marks_array))
print("Standard Deviation:", np.std(marks_array))

# 4. Prepare data for machine learning
X = df[["study_hours"]]
y = df["marks"]

X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.25, random_state=42
)

# 5. Train a Linear Regression model
model = LinearRegression()
model.fit(X_train, y_train)

# 6. Predict marks for the test dataset
predictions = model.predict(X_test)

results = pd.DataFrame({
    "Actual Marks": y_test.to_numpy(),
    "Predicted Marks": np.round(predictions, 2)
})

print("\n4. Actual vs Predicted Marks")
print(results)

# 7. Evaluate the trained model
print("\n5. Model Evaluation")
print(
    "Mean Absolute Error:",
    round(mean_absolute_error(y_test, predictions), 2)
)

print(
    "R-squared Score:",
    round(r2_score(y_test, predictions), 3)
)

# 8. Predict marks for a student who studies 7.5 hours
new_student = pd.DataFrame({"study_hours": [7.5]})
predicted_marks = model.predict(new_student)[0]

print("\n6. New Student Prediction")
print("Study Hours: 7.5")
print("Predicted Marks:", round(predicted_marks, 2))

print("\nAll Pandas, NumPy and ML tests completed.")