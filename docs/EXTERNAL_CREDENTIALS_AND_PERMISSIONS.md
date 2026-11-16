# External Credentials, Permissions, and Submission Audit
## Real-Time Gen AI Customer Service Bot

**Target Submission Deadline:** 16 December 2026  
**Final Submission Policy:** One-time submission; no post-submission revisions allowed.  

---

### 1. GitHub Remote & Collaborator Permissions

#### Target Repository
`https://github.com/tanishasoni2414-dev/-Real-Time-Gen-AI-Customer-Service-Bot.git`

#### Permission Status & Action Required
- **Current Status:** During `git push origin main`, GitHub returns `HTTP 403: Permission to tanishasoni2414-dev/-Real-Time-Gen-AI-Customer-Service-Bot.git denied to dk124421`.
- **Root Cause:** The Git Credential Manager on this machine is authenticated as user `dk124421`.
- **Required Action (Choose either A or B):**
  - **Action A (Recommended):** Add `dk124421` as a collaborator with write access under repository **Settings -> Collaborators** on GitHub.
  - **Action B:** Generate a GitHub Personal Access Token (PAT) with `repo` scope from `tanishasoni2414-dev` and update the local remote URL via:
    ```bash
    git remote set-url origin https://<TOKEN>@github.com/tanishasoni2414-dev/-Real-Time-Gen-AI-Customer-Service-Bot.git
    ```

---

### 2. AI / LLM API Credentials

- **Google Gemini API Key:** Required for Gemini 1.5 model inference.
  - Configure via `.env` file: `GOOGLE_API_KEY=your_key_here`.
  - Fallback: Local offline embeddings (`sentence-transformers/all-MiniLM-L6-v2`) and local rule-based intent fallbacks are available if offline.
- **OpenAI API Key (Optional):** Optional secondary fallback for hybrid model evaluation.

---

### 3. Google Drive Dataset Permissions (Requirement B)

- **Dataset Target Folder:** `datasets/` containing 9 standardized subdirectories.
- **Permission Requirement:** Must be shared with **"Anyone with the link can view"** so evaluating mentors can access without login impediments.
- **Verification Rule:** Google Drive sharing link must be manually verified in a private browsing window before entering into `FINAL_SUBMISSION_CHECKLIST.md`.

---

### 4. WhatsApp Contact Requirement (Requirement C)

- **Format:** `+91 XXXXXXXXXX`
- **Security Rule:** **Never commit phone numbers into Git, configuration files, or public documentation.**
- **Action:** Must be entered manually into the internship portal during final submission on or before **16 December 2026**.
