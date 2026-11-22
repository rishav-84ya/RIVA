# RIVA architecture

```text
                   ┌──────────────────────────────┐
                   │       VS Code / Continue     │
                   └──────────────┬───────────────┘
                                  │ OpenAI-compatible HTTP
                                  ▼
                   ┌──────────────────────────────┐
                   │       Local server.py        │
                   │   http://127.0.0.1:8000/v1   │
                   └──────────────┬───────────────┘
                                  │ Gradio client + URL lookup
                                  ▼
┌────────────────────┐   ┌──────────────────────────────┐
│ Supabase           │◄──│ Kaggle notebook / Gradio     │
│ app_state + data   │   │ Qwen3-8B on GPU 0            │
└─────────▲──────────┘   │ Qwen2.5-Coder-7B on GPU 1    │
          │              └──────────────────────────────┘
          │
┌─────────┴──────────┐
│ Cloudflare Worker  │  Optional public dashboard/API gateway
│ worker.js          │
└────────────────────┘
```

The Kaggle notebook, Cloudflare Worker and local bridge are separate processes/services. Supabase shares the current Kaggle Gradio URL and persistent application data between them.
