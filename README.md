<div align="center">

<img src="docs/riva-cinematic-core.svg" width="100%" alt="RIVA cinematic animated dual-model neural core"/>

<img src="https://readme-typing-svg.demolab.com?font=Fira+Code&size=20&pause=1100&color=62E8FF&center=true&vCenter=true&width=700&lines=Reasoning+%2B+Code;Two+Models.+One+Platform.;Cloud+GPU+%2F+Developer+Intelligence" alt="Reasoning and code — two models, one platform"/>

# RIVA — Rishav Intelligent Virtual Assistant

**Dual-model intelligence · Cloud GPU inference · Developer integration**

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](requirements.txt) [![Kaggle](https://img.shields.io/badge/Kaggle-Dual_T4-20BEFF?style=for-the-badge&logo=kaggle&logoColor=white)](kaggle/) [![Supabase](https://img.shields.io/badge/Supabase-State-3ECF8E?style=for-the-badge&logo=supabase&logoColor=white)](database/) [![Cloudflare](https://img.shields.io/badge/Cloudflare-Gateway-F38020?style=for-the-badge&logo=cloudflare&logoColor=white)](cloudflare/)

[![Launch RIVA AI](https://img.shields.io/badge/LAUNCH-RIVA_AI-7C3AED?style=for-the-badge&logo=cloudflare&logoColor=white)](https://riva-ai.officialtips527.workers.dev/)

[Open RIVA Web Dashboard](https://riva-ai.officialtips527.workers.dev/) · [Quick start](#1-requirements) · [Architecture](docs/ARCHITECTURE.md) · [VS Code](#6-configure-continue-in-vs-code) · [Security](SECURITY.md)

</div>

---

![Animated illustration of Inference routes](docs/project-motion.svg)

## How RIVA handles a request

A chat question and a code completion take different paths through RIVA. The [Kaggle runtime](kaggle/RIVA_Kaggle_All_In_One.ipynb) keeps both models loaded on separate T4 GPUs so you can switch tasks without reloading model weights.

| Task | Model ID | Where it runs |
| --- | --- | --- |
| Explain a concept or reason through a question | `riva-chat` | Qwen3-8B on GPU 0 |
| Generate code or explain a function | `riva-coder` | Qwen2.5-Coder-7B on GPU 1 |

**Try both paths.** Ask the chat model to explain why accuracy can be misleading on imbalanced fraud data. Then ask the coding model to write a Python function that reports precision and recall from held-out predictions. Check its output against a small example with known labels.

The dashboard can load while the GPU session is offline. If you can open the page but receive no response, check the [start-up order](#7-start-up-order) and the [runtime connection](docs/ARCHITECTURE.md).

## Intelligence fabric

[![Architecture diagram](https://gitdiagram.com/diagram-badge.svg)](https://gitdiagram.com/rishav-84ya/riva?utm_source=readme&utm_medium=badge)

<img src="docs/riva-intelligence-fabric.svg" width="100%" alt="Animated RIVA client, gateway, runtime, state and dual GPU architecture"/>

| Layer | Explore |
|---|---|
| Reasoning and coding | [Dual-model Kaggle runtime](kaggle/RIVA_Kaggle_All_In_One.ipynb) |
| Developer experience | [Continue configuration](vscode/) · [Local API bridge](server.py) |
| Persistent state | [Supabase schema](database/riva_supabase.sql) |
| Edge connectivity | [Cloudflare gateway](cloudflare/worker.js) · [Dashboard](https://riva-ai.officialtips527.workers.dev/) |

> RIVA connects independently deployed components. The animated diagram represents architecture, not live service status.

## Inside the intelligence platform

<div align="center">
<img src="docs/riva-visual.svg" alt="RIVA architecture components" width="900"/>
</div>

| Reasoning core | Coding core | Compute layer |
| :---: | :---: | :---: |
| **Qwen3-8B** | **Qwen2.5-Coder-7B** | **2 × NVIDIA T4** |
| Chat and reasoning | Code assistance | Kaggle GPU runtime |

## Explore RIVA

| 🧠 Intelligence | ⚡ Infrastructure |
| :--- | :--- |
| **Chat & reasoning** — Qwen3-8B | **GPU inference** — [Kaggle notebook](kaggle/) |
| **Code assistant** — Qwen2.5-Coder-7B | **Persistent state** — [Supabase SQL](database/) |
| **IDE integration** — [Continue configuration](vscode/) | **Edge gateway** — [Cloudflare Worker](cloudflare/) |
| **OpenAI-compatible API** — [Python bridge](server.py) | **Security guidance** — [Security policy](SECURITY.md) |

> [!TIP]
> New to RIVA? Follow the setup sequence below: Supabase → Kaggle → optional Cloudflare → local bridge → VS Code.

---

RIVA is a two-model assistant runtime designed for a Kaggle dual-T4 session, with a Supabase-backed state store, an optional Cloudflare Worker dashboard/API, and a local OpenAI-compatible bridge for Continue in VS Code.

## Repository layout

```text
RIVA/
├── README.md
├── SECURITY.md
├── .gitignore
├── .env.example
├── requirements.txt
├── server.py
├── kaggle/
│   └── RIVA_Kaggle_All_In_One.ipynb
├── cloudflare/
│   └── worker.js
├── database/
│   └── riva_supabase.sql
├── vscode/
│   ├── continue-config.yaml
│   └── opencode.json.example
└── docs/
    └── ARCHITECTURE.md
```

## 1. Requirements

### Cloud runtime
- Kaggle account with notebook GPU access.
- **2 × NVIDIA T4** selected as the accelerator (the notebook requires two visible CUDA GPUs).
- Notebook internet access enabled.
- Supabase project.
- Optional Cloudflare account if you want the public Worker dashboard/API.

### Local PC for VS Code
- Windows, macOS or Linux.
- Python 3.10+ recommended.
- VS Code.
- Continue extension.
- Internet connection to reach the Kaggle-hosted Gradio runtime through Supabase URL discovery or a manually configured Gradio URL.

## 2. Create Supabase project and database

1. Open [Supabase](https://supabase.com/) and create a new project.
2. Open **SQL Editor → New query**.
3. Open `database/riva_supabase.sql` from this repository, copy its complete contents and paste them into the SQL Editor.
4. Click **Run** and confirm that the tables/functions were created.
5. Open **Project Settings → API** (the exact UI wording may vary):
   - Copy the Project URL.
   - Copy the **service_role secret key** for Kaggle and Cloudflare only.
   - Copy the publishable/anon key for the local PC bridge.
6. Never use the service-role key in browser JavaScript, Continue config, or a public GitHub repository.

### Supabase keys used by each component

| Component | Environment/secret | Key type |
|---|---|---|
| Kaggle notebook | `SUPABASE_URL` | Project URL |
| Kaggle notebook | `SUPABASE_KEY` | Service-role secret |
| Cloudflare Worker | `SUPABASE_URL` | Project URL |
| Cloudflare Worker | `SUPABASE_SECRET_KEY` | Service-role secret |
| Local `server.py` | `SUPABASE_URL` | Project URL |
| Local `server.py` | `SUPABASE_ANON_KEY` | Publishable/anon key |

The SQL intentionally grants the anon role read access only to the `riva-core` runtime status/URL rows in `app_state` and `gradio_urls`. Private chat, memories, projects, documents, and audit tables remain restricted to `service_role`.

## 3. Configure Kaggle Secrets

1. Open Kaggle → **Code → New Notebook** (or open your existing notebook).
2. Upload `kaggle/RIVA_Kaggle_All_In_One.ipynb`.
3. Open **Add-ons → Secrets**.
4. Add these secrets (names must match exactly):

| Secret name | Value |
|---|---|
| `SUPABASE_URL` | Your Supabase project URL |
| `SUPABASE_KEY` | Supabase service-role secret key |
| `APP_USERNAME` | Strong Gradio login username |
| `APP_PASSWORD` | Strong, unique Gradio login password |
| `RIVA_API_KEY` | Long random API key (32+ random bytes recommended) |
| `HF_TOKEN` | Optional Hugging Face token, if required for model access |

5. Give the notebook access to each secret.
6. Enable **Internet** in notebook settings.
7. Select **GPU → 2 × T4** (or the equivalent dual-T4 option shown by Kaggle).
8. Save, restart the session, and use **Run All** from the first cell.
9. Wait for the final launch cell to report that RIVA is online and print its temporary Gradio HTTPS URL.

`SUPABASE_KEY` is privileged. Do not paste it into notebook code cells. The notebook reads it from Kaggle Secrets.

## 4. Deploy the Cloudflare Worker (optional public dashboard/API)

The Worker is a separate JavaScript deployment. It is not run inside Kaggle.

1. Open [Cloudflare Dashboard](https://dash.cloudflare.com/).
2. Go to **Workers & Pages → Create → Worker**.
3. Create a Worker named `riva` (or your preferred name).
4. Open its editor and replace the starter code with the complete contents of `cloudflare/worker.js`.
5. Deploy the Worker.
6. Open the Worker **Settings → Variables and Secrets** section and add the following values as **secrets** where indicated:

| Variable | Required? | Value |
|---|---:|---|
| `SUPABASE_URL` | Yes | Supabase project URL |
| `SUPABASE_SECRET_KEY` | Yes | Supabase service-role secret key |
| `RIVA_ACCESS_USER` | Yes | Username protecting Worker dashboard/API routes |
| `RIVA_ACCESS_PASSWORD` | Yes | Strong Worker access password |
| `RIVA_API_KEY` | Yes | Same API key used by the Kaggle notebook |
| `GRADIO_USERNAME` | Yes | Same value as Kaggle `APP_USERNAME` |
| `GRADIO_PASSWORD` | Yes | Same value as Kaggle `APP_PASSWORD` |
| `CSRF_SECRET` | Recommended | Separate long random secret |
| `CORE_STATE_ID` | No | `riva-core` (default) |
| `TAVILY_API_KEY` | No | Optional; used only if enabling the Worker Deep Research integration |
| `RIVA_RUNTIME_HOSTS` | No | Comma-separated extra allowed Gradio/tunnel host suffixes, only if needed |

7. Save and deploy again after adding secrets.
8. Open the [RIVA Worker dashboard](https://riva-ai.officialtips527.workers.dev/). Sign in with `RIVA_ACCESS_USER` and `RIVA_ACCESS_PASSWORD`.
9. Once Kaggle is online, the Worker reads the current runtime URL from Supabase `app_state`.

**Important:** do not set the Worker access username/password equal to the Kaggle Gradio username/password unless you deliberately want that. They protect different layers. The Worker also needs the Gradio credentials to authenticate to the Kaggle-hosted Gradio app.

The Worker code now fails closed: if Worker Basic Auth credentials are missing, protected routes reject requests instead of silently becoming public. `/health` and the OpenAI integration-discovery endpoint are intentionally public.

## 5. Run the local bridge for VS Code / Continue

The local bridge runs on your PC. It discovers the current Gradio URL from Supabase and forwards Continue requests to the Kaggle runtime.

### Windows PowerShell

```powershell
git clone https://github.com/rishav-84ya/RIVA.git
cd RIVA

py -m venv .venv
.venv\Scripts\Activate.ps1

python -m pip install --upgrade pip
pip install -r requirements.txt

Copy-Item .env.example .env
notepad .env
```

Fill `.env` with your own values:

```dotenv
RIVA_HOST=127.0.0.1
RIVA_PORT=8000
RIVA_API_KEY=REPLACE_WITH_THE_SAME_LONG_RANDOM_RIVA_API_KEY

SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
SUPABASE_ANON_KEY=YOUR_SUPABASE_PUBLISHABLE_OR_ANON_KEY

GRADIO_USERNAME=YOUR_KAGGLE_APP_USERNAME
GRADIO_PASSWORD=YOUR_KAGGLE_APP_PASSWORD
GRADIO_API_NAME=/frontend_chat

# Optional fallback if you do not want Supabase URL discovery:
# GRADIO_URL=https://YOUR-CURRENT-GRADIO-SHARE-URL.gradio.live
```

`SUPABASE_ANON_KEY` is safe for this bridge only because the SQL grants it read access to the runtime URL/status rows. Do not put `SUPABASE_KEY` (service-role) in this local `.env`.

Start the bridge:

```powershell
python server.py
```

Keep this terminal open. The local OpenAI-compatible API is:

```text
http://127.0.0.1:8000/v1
```

Check the bridge:

```text
http://127.0.0.1:8000/health
```

The health route confirms that the local process is responding; use `/status` from Continue or the bridge's status behavior to check the remote Kaggle runtime.

## 6. Configure Continue in VS Code

1. Install **Continue** from the VS Code Extensions marketplace.
2. Open Continue settings and locate its YAML configuration.
3. Copy `vscode/continue-config.yaml` into your Continue config.
4. Replace `YOUR_LOCAL_RIVA_API_KEY` with the same value as `RIVA_API_KEY` in `.env`.
5. Confirm the bridge is running on `127.0.0.1:8000`.
6. Select `RIVA Coder 7B` for coding/edit/apply and `RIVA Qwen 8B` for chat/reasoning.

The included Continue configuration follows the requested model names:
- `riva-coder` — Qwen2.5-Coder-7B on GPU 1.
- `riva-chat` — Qwen3-8B on GPU 0.

If your installed Continue version uses a newer config schema, use its current YAML format while retaining the same provider URL, model IDs and API key.

## 7. Start-up order

1. Supabase project → run SQL script.
2. Kaggle → add Secrets → choose dual T4 → run all notebook cells.
3. Wait until the notebook reports RIVA online and the Gradio URL is published.
4. Cloudflare Worker → deploy/configure secrets (if using the public dashboard).
5. Local PC → install dependencies, configure `.env`, run `python server.py`.
6. VS Code → configure Continue and select a RIVA model.

## 8. Troubleshooting

| Problem | What to check |
|---|---|
| Notebook says two CUDA GPUs required | Select the dual-T4 accelerator and restart the Kaggle session. |
| Supabase preflight fails | Check project URL, `SUPABASE_KEY` service-role value, SQL script and Kaggle secret access. |
| `riva-core` row missing | Run `database/riva_supabase.sql` in Supabase SQL Editor. |
| Gradio login fails | Ensure Kaggle `APP_USERNAME`/`APP_PASSWORD` match local `GRADIO_USERNAME`/`GRADIO_PASSWORD` and Worker `GRADIO_*`. |
| Worker returns 401 | Check `RIVA_ACCESS_USER` and `RIVA_ACCESS_PASSWORD`; for `/v1`, check `RIVA_API_KEY`. |
| Local bridge returns 503 | Set `RIVA_API_KEY` in `.env`, restart `server.py`. |
| Local bridge cannot discover runtime URL | Confirm Kaggle is online and Supabase `app_state.current_url` is populated; alternatively set a current `GRADIO_URL`. |
| Gradio URL changed | With Supabase discovery enabled, the bridge refreshes from `app_state`; otherwise update `GRADIO_URL`. |
| Model download fails | Check Kaggle internet access and add `HF_TOKEN` if the model requires authenticated access. |

## 9. Notes about the architecture

- The Kaggle notebook is the GPU inference/runtime layer.
- Supabase stores application state and persistent data.
- Cloudflare Worker is an optional public UI/API gateway.
- `server.py` is a separate local bridge for Continue/VS Code.
- The Worker JavaScript, SQL schema and local Python bridge cannot be merged into one executable Python notebook because they run in different environments. The notebook includes the runbook and all runtime cells; companion source files remain separate and are referenced here.
- The notebook's two-model configuration is text-only for Qwen3-8B/Qwen2.5-Coder-7B; do not assume native image input is supported by those model checkpoints.

---

<p align="center">
  <a href="https://github.com/rishav-84ya"><img src="https://raw.githubusercontent.com/rishav-84ya/rishav-84ya/main/art/rishav.png" width="54" height="54" alt="Rishav Chaurasiya pixel portrait"></a><br>
  <strong>Rishav Chaurasiya</strong><br>
  <a href="https://github.com/rishav-84ya">GitHub profile · @rishav-84ya</a> &nbsp; · &nbsp; <a href="https://github.com/rishav-84ya/RIVA">Repository</a> &nbsp; · &nbsp; <a href="https://github.com/rishav-84ya?tab=repositories">All projects</a>
</p>
