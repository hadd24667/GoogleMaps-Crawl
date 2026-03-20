import pandas as pd
import matplotlib.pyplot as plt

# =========================
# 1. Load dataset
# =========================

file_path = "crawl_danang_food_places.jsonl"

df = pd.read_json(file_path, lines=True)

print("Shape:", df.shape)
print("\nColumns:")
print(df.columns)

print("\nSample data:")
print(df.head())

# =========================
# 2. Basic statistics
# =========================

print("\n=== Numeric statistics ===")
print(df[['rating','total_reviews']].describe())

# =========================
# 3. Missing values
# =========================

print("\n=== Missing values (null or empty strings) ===")
missing_counts = df.isnull().sum()

# Also count empty strings for object columns
for col in df.select_dtypes(include='object').columns:
    missing_counts[col] += (df[col] == '').sum()

print(missing_counts)

# =========================
# 4. Rating distribution
# =========================

plt.figure(figsize=(8,5))
plt.hist(df['rating'].dropna(), bins=20)
plt.title("Distribution of Ratings")
plt.xlabel("Rating")
plt.ylabel("Number of restaurants")
plt.show()

# =========================
# 5. Review count distribution
# =========================

plt.figure(figsize=(8,5))
plt.hist(df['total_reviews'].dropna(), bins=30)
plt.title("Distribution of Review Counts")
plt.xlabel("Total Reviews")
plt.ylabel("Number of restaurants")
plt.show()

# =========================
# 6. Cuisine group distribution
# =========================

cuisine_counts = df['cuisine_group'].value_counts()

plt.figure(figsize=(8,5))
cuisine_counts.plot(kind='bar')
plt.title("Cuisine Group Distribution")
plt.xlabel("Cuisine")
plt.ylabel("Count")
plt.show()

print("\nTop cuisine groups:")
print(cuisine_counts.head(10))

# =========================
# 7. Google category distribution
# =========================

top_categories = df['category_google'].value_counts().head(10)

plt.figure(figsize=(8,5))
top_categories.plot(kind='bar')
plt.title("Top Google Categories")
plt.xlabel("Category")
plt.ylabel("Count")
plt.show()

# =========================
# 8. Rating vs Reviews
# =========================

plt.figure(figsize=(8,5))
plt.scatter(df['total_reviews'], df['rating'], alpha=0.5)
plt.title("Rating vs Number of Reviews")
plt.xlabel("Total Reviews")
plt.ylabel("Rating")
plt.show()

# =========================
# 9. High rating restaurants
# =========================

high_rating = df[df['rating'] >= 4.5]

print("\nRestaurants with rating >= 4.5:")
print(high_rating[['name','rating','total_reviews']].head(10))

# =========================
# 10. Detect duplicates by name + address
# =========================

# Chuẩn hoá dữ liệu để so sánh
df['name_norm'] = df['name'].str.lower().str.strip()
df['address_norm'] = df['address'].str.lower().str.strip()

# Tìm duplicate
duplicates = df[df.duplicated(subset=['name_norm','address_norm'], keep=False)]

print("\n=== DUPLICATE PLACES (by name + address) ===")

if duplicates.empty:
    print("No duplicates found")
else:
    for idx, row in duplicates.iterrows():
        print(f"""
Row index : {idx}
Name      : {row['name']}
Address   : {row['address']}
-----------------------------------
""")