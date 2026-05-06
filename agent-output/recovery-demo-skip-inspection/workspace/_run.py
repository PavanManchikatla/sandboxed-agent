import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

df = pd.read_csv('sales.csv', skiprows=2)
print('shape:', df.shape)
print('columns:', df.columns.tolist())

top3 = df.nlargest(3, 'revenue')[['name', 'revenue']]
print('\nTop 3 customers by revenue:')
print(top3.to_string(index=False))

fig, ax = plt.subplots(figsize=(7, 4))
ax.bar(top3['name'], top3['revenue'], color=['#1f77b4', '#ff7f0e', '#2ca02c'])
ax.set_title('Top 3 customers by revenue')
ax.set_ylabel('Revenue ($)')
plt.tight_layout()
plt.savefig('top3.png')
print('saved top3.png')
