# Scoring System

The pipeline uses a two-stage scoring system to evaluate job relevance.

## Stage 1: Keyword-Based Scoring

**Script:** `src/scoring/score_jobs.py`

Fast, rule-based scoring. The rules are in the `scoring` section of `config/settings.yaml`.

### How It Works

1. For each job, combine title, location and description into a single text
2. Check the words of each rule against the text
3. If any word matches, add the rule's points to the score
4. Each rule counts only once

Words match whole words, in upper or lower case. A `*` at the end matches any ending,
so `automat*` finds "automation" and "automatisierung".

### Score Tiers

| Tier | Score Range | Meaning |
|------|:---:|---------|
| Premium | 150+ | Strong match on multiple dimensions |
| Standard | 80-149 | Good match, worth reviewing |
| Low | 20-79 | Marginal match, review if time permits |
| Filtered | <20 | Below threshold, not shown |

## Stage 2: LLM-Based Scoring

**Script:** `src/scoring/llm_scorer.py`

Uses Claude API (Haiku model) for context-aware scoring. Only runs on jobs that have a description available.

### 5 Scoring Dimensions

| Dimension | Weight | What It Measures |
|-----------|:---:|-----------------|
| Day-to-Day Fit | 35% | Does the actual daily work match what you want? |
| Growth Potential | 20% | Can you learn, grow, and shape the role? |
| Culture Fit | 15% | Remote-friendly? Flexible? Autonomous? |
| Skills Match | 20% | Do your skills match requirements? |
| Compensation Match | 10% | Is the salary likely in your range? |

### How It Works

1. Load your candidate profile from `config/candidate_profile.md`
2. For each job with a description, send to Claude:
   - Your profile
   - The job title, company, location, description
   - Scoring prompt with the 5 dimensions
3. Claude returns a JSON with 0-100 scores per dimension
4. Weighted average becomes the final LLM score
5. Score is stored in the database

### Cost

- **Model:** Claude Haiku (cheapest Anthropic model)
- **Per job:** ~800 input tokens + ~200 output tokens = approximately $0.0003
- **50 jobs/day:** ~$0.015/day, roughly $0.45/month
- **Bulk scoring:** 1000 jobs = approximately $0.30

## Two-Layer Filter

**Script:** `src/scoring/apply_filter.py`

After scoring, a separate filter removes obviously irrelevant jobs.

All word lists are in the `filters` section of `config/settings.yaml`. Only the job title is checked.

### Layer 1: Hard Title Blocks

| Switch | Hides when `false` |
|-----------|---------|
| `allow_senior_roles` | "Senior", "Lead", "Director", "Head of" |
| `allow_contract_roles` | "Freelance", "Befristet", "PhD", "Master Thesis" |
| `allow_internships` | "Werkstudent", "Praktikum", "Internship", "Trainee" |

**Exceptions:** "(Senior)" in parentheses = flexible posting, NOT blocked. Senior titles that also
name one of your `keep_levels` are kept too.

### Layer 2: Relevance

1. A title containing one of your `job_titles` is always relevant
2. Titles containing a `never_show` word are hidden
3. Other titles need at least one of the `relevant_words`. An empty list allows all of them.
