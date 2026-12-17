name: Sync Indiana Basketball Games on: schedule: - cron: '*/30 * * * *' workflow_dispatch:
permissions: contents: write
jobs: scrape: runs-on: ubuntu-latest steps: - name: Checkout repository uses: actions/checkout@v4
  - name: Set up Python
    uses: actions/setup-python@v5
    with:
      python-version: '3.11'

  - name: Install dependencies
    run: pip install requests beautifulsoup4

  - name: Run scraper
    run: python scraper.py

  - name: Commit updated games JSON
    run: |
      git config --local user.email "github-actions[bot]@users.noreply.github.com"
      git config --local user.name "github-actions[bot]"
      git add games_2026_27.json
      git diff --quiet && git diff --staged --quiet || git commit -m "Update games_2026_27.json"
      git push
