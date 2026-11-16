# Project Datasets & Google Drive Package
## Real-Time Gen AI Customer Service Bot

This directory contains legitimate synthetic and publicly permitted sample datasets structured specifically for the six assignments of the internship project and Google Drive submission requirements.

---

### Directory Structure & Purpose

```
datasets/
├── README.md                      # Dataset manifest, licensing, and documentation
├── documents/                     # Long-form product documentation, course syllabi, user manuals
├── product_faqs/                  # Structured Q&A pairs (categorized by technical, billing, course)
├── policies/                      # Company policies with metadata (active, expired, future-dated)
├── troubleshooting_guides/        # Diagnostic workflows, error codes, and step-by-step solutions
├── sample_invoices/               # Synthetic customer invoices (PDF/Image) for OCR extraction testing
├── sample_screenshots/            # Synthetic application error dialogs and UI screenshots
├── product_images/                # Synthetic catalog product imagery for visual cross-checking
├── multilingual_samples/          # Parallel conversations in English, Hindi, Spanish, French
└── test_datasets/                 # Edge cases: blurred images, prompt injections, duplicate files
```

---

### Data Privacy & Synthetic Data Compliance
- **Zero Real PII:** All customer names, email addresses, phone numbers, and addresses are strictly synthetic (RFC 2606 domain names, fictional addresses).
- **Payment Masking:** Credit card numbers use standard dummy test ranges (e.g. 4111-XXXX-XXXX-1111) and are automatically scrubbed in logs and responses.
- **Licensing:** All base FAQ data is adapted from open educational coursework under CC-BY-4.0. Custom policies, synthetic invoices, and evaluation sets were generated specifically for this project.

---

### Google Drive Upload Instructions (Submission Requirement B)
1. Compress or sync this entire `datasets/` directory into a Google Drive folder named:  
   `Real-Time-Gen-AI-Customer-Service-Bot-Datasets-Tanisha-Soni`
2. Set permissions to **"Anyone with the link can view"**.
3. Record and verify the sharing link in `FINAL_SUBMISSION_CHECKLIST.md` prior to the **16 December 2026** deadline.
