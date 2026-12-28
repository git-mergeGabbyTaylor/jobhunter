# JobHunter — Antigravity Job Hunt Assistant

An open-source, free-tier-efficient job hunting system built for **Antigravity**. It uses lightweight local Python scripts (standard library only, zero `pip install` needed) for deterministic job discovery, keyword pre-filtering, and local PDF generation—reserving LLM tokens only for evaluating fit, tailoring truthful resumes, and filling out applications.

## How It Works

1. **Master Resume (`data/master_resume.md`)**: Your single source of truth in compact Markdown.
2. **Zero-Token Pre-Filter (`scripts/search_jobs.py`)**: Queries public Greenhouse, Lever, and Ashby job boards (`config/boards.json`), skips previously seen listings, filters by location/remote preferences, and stages top keyword matches in `data/staging_candidates.json` (without cluttering `data/jobs/`).
3. **70% Fit Evaluation (`.agents/skills/job-hunt/SKILL.md`)**: Evaluates each candidate against your master resume (ignoring unrelated filler text) and saves only roles where you meet at least **70%** of the genuine requirements.
4. **Gate Check Before Tailoring**: Checks for reCAPTCHA, login walls, or anti-bot gates before spending tokens tailoring a resume—flagging gated roles for manual submission instead.
5. **Resume Tailoring & PDF Export (`.agents/skills/tailor-resume/SKILL.md` + `scripts/md_to_pdf.py`)**: Generates `<Full Name> - Resume - <Company> - <Job Title>.md` (100% truthful to your master resume) and converts it locally to an ATS-friendly PDF using headless Chrome (with the same convention for cover letters: `<Full Name> - Cover Letter - <Company> - <Job Title>.pdf`).
6. **Assisted Application (`.agents/skills/apply-job/SKILL.md`)**: Uses Antigravity's `browser` subagent to fill and submit unblocked applications, and pauses to notify you if it hits a human-verification check, login wall, or unknown question.

## Quick Start

1. **Clone the repository** and open it in Antigravity:
   ```bash
   git clone https://github.com/git-mergeGabbyTaylor/jobhunter.git
   cd jobhunter
   ```
2. **Add your personal data** (all personal files are gitignored so your PII stays local):
   ```bash
   cp data/master_resume.example.md data/master_resume.md
   cp data/profile.example.json data/profile.json
   ```
   - Paste/convert your resume into `data/master_resume.md`.
   - Fill out `data/profile.json` with your contact info, `target_titles`, `keywords`, location preferences, and `application_defaults` (US work authorization, sponsorship, desired salary, start date, country, current employer, etc.) so the apply agent rarely has to pause to ask.
3. **Customize target companies** in `config/boards.json` (Greenhouse, Lever, and Ashby board slugs).
4. **Requirements**:
   - Python 3.10+ (no `pip install` needed—standard library only)
   - Google Chrome or Chromium (for local Markdown-to-PDF export)
5. **Run a job hunt** in Antigravity:
   > "Run the job-hunt skill on Ashby and Lever boards to find matching jobs, tailor my resume, and apply."

   *(Tip: Ashby and Lever boards typically have far fewer automated form blocks than Greenhouse, which often embeds invisible reCAPTCHA.)*

## Privacy & Git Safety

These paths are in `.gitignore` so your personal information, tailored resumes, and application history are never committed to GitHub:
- `data/master_resume.md`
- `data/profile.json`
- `data/jobs/`
- `data/applications.json`
- `data/seen_jobs.json`
- `data/staging_candidates.json`
