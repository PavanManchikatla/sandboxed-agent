
import pandas as pd
import matplotlib.pyplot as plt

# Re-load (state may be fresh)
df = pd.read_csv('sales.csv', skiprows=1)
df.columns = df.columns.str.strip()
df['revenue'] = pd.to_numeric(df['revenue'].astype(str).str.replace(',', '').str.strip(), errors='coerce')
df['name'] = df['name'].str.strip()

# Top 3 by revenue
top3 = df.nlargest(3, 'revenue')[['name', 'revenue']].reset_index(drop=True)
print("Top 3 Customers by Revenue:")
print(top3.to_string(index=False))

# Bar chart
colors = ['#2563EB', '#3B82F6', '#93C5FD']
fig, ax = plt.subplots(figsize=(8, 5))
bars = ax.bar(top3['name'], top3['revenue'], color=colors, edgecolor='white', width=0.5)

# Value labels on bars
for bar in bars:
    height = bar.get_height()
    ax.text(bar.get_x() + bar.get_width() / 2, height + 400,
            f'${height:,.0f}', ha='center', va='bottom', fontsize=12, fontweight='bold')

ax.set_title('Top 3 Customers by Revenue', fontsize=15, fontweight='bold', pad=15)
ax.set_xlabel('Customer', fontsize=12)
ax.set_ylabel('Revenue (USD)', fontsize=12)
ax.set_ylim(0, top3['revenue'].max() * 1.18)
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, _: f'${x:,.0f}'))
ax.spines[['top', 'right']].set_visible(False)
plt.tight_layout()
plt.savefig('top3.png', dpi=150)
plt.close()
print("Chart saved to top3.png")
