# MediSwift AI

MediSwift AI is a local medicine-delivery demo. FastAPI serves three HTML/JavaScript dashboards and coordinates shop inventory, prescription review, checkout and courier fulfillment.

## Start the demo on Windows

From the project directory, run this in PowerShell.

```powershell
.\.venv\Scripts\python.exe -m backend.demo
```

Open [MediSwift AI](http://127.0.0.1:8010/) or [Swagger API docs](http://127.0.0.1:8010/docs). Keep the terminal running. FastAPI serves the frontend and API on the same port.

For a fresh checkout, run `py -m venv .venv` and `.\.venv\Scripts\python.exe -m pip install -r requirements.txt` before starting. Use `--port 8011` if port 8010 is busy. The default demo stores its SQLite database and uploaded fixtures in `.mediswift-demo`. Use `--data-dir .mediswift-demo/fresh` for a separate demo dataset.

### Run with Uvicorn reload

From the project root, run:

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

Open [the demo on port 8000](http://127.0.0.1:8000/), click **Register**, and choose **Customer**, **Pharmacy owner**, or **Delivery partner**. Sign in with the new email and password. New pharmacy owners can save a pharmacy profile before listing stock. The root `main:app` entry point uses the local SQLite demo data and seeds the built-in accounts. Keep this entry point on localhost.

## Demo accounts

On the sign-in page, select a **Try** button or enter the matching credentials. The three accounts share the password `MediSwiftDemo2026!`. These are local demo credentials.

| Dashboard | Email | What you can do |
|---|---|---|
| Customer | `customer@mediswift.demo` | Search, filter by pharmacy, attach a prescription, enter an address or attach a location, submit demo payment and track orders |
| Pharmacy | `pharmacy@mediswift.demo` | Set pickup details, manage inventory, review prescriptions, accept orders and demo payments, assign couriers and record demo payouts |
| Delivery | `courier@mediswift.demo` | View assigned orders and map links, accept assignments, confirm pickup and complete delivery |

The dashboards use a navy, cobalt and mint pharmacy theme. The customer catalogue and checkout sit side by side on wider screens and stack on smaller screens.

Each tab keeps its own sign-in session. Use **Refresh orders** after another role updates the order.

## Try a prescription order

1. Download the [fictional prescription image](http://127.0.0.1:8010/demo-prescription.png) or choose `frontend/demo-prescription.png` from the project folder.
2. As **Customer**, search for **Demo Prescription Tablet** and add one to the cart. In **Prescription**, select the image, type `Demo Prescription Tablet` in the optional names field, and click **Attach prescription**. Use `25 Demo Residency, Pune` as the delivery address. Choose **Demo online payment**, then select **Submit order request**. The order should show **awaiting prescription review**.
3. As **Pharmacy**, open that order, click **Load prescription**, and download and inspect the fixture. Enter a fictional review note, save the approval, and click **Accept order**.
4. As **Customer**, refresh orders and select **Submit demo online payment**. As **Pharmacy**, refresh, select **Accept demo payment**, mark the order **ready for pickup**, and assign **Demo Courier**.
5. As **Delivery**, verify the pharmacy pickup and customer delivery locations. Select **Accept delivery**, **Confirm pickup**, **Start delivery**, and **Complete delivery**.
6. As **Pharmacy**, select **Record demo courier payout**. As **Customer**, refresh and verify the order shows **delivered**.

For a simpler test, order **Demo Saline**, choose **Simulated cash on delivery**, and skip the prescription and online payment steps. Delivery completion records the simulated cash collection. To test pharmacy inventory, add a fictional product or update its stock, then search for it as the customer. Rejecting a prescription or cancelling before pickup releases reserved stock.

## Local AI

The demo includes literal catalogue search for typed names. OCR is outside this workflow. If you have Ollama and an installed model, enable optional local ranking with the command below.

```powershell
.\.venv\Scripts\python.exe -m backend.demo --ollama-model qwen2.5:3b
```

The model receives typed names and literal catalogue candidates through the loopback Ollama endpoint. It can reorder candidates while the original candidate set remains intact. The service falls back to literal matches if Ollama is unavailable. The pharmacy reviews the original uploaded file and makes the decision for each order. No hosted AI API key is required.

## Medicine information chat

Sign in as a customer and open **Medicine information chat** on the dashboard. Try `fever`, `What is Claritin used for?`, or `headache or sneezing`. The panel shows product-specific summaries and US DailyMed label links. The reference library currently covers Tylenol Regular Strength 325 mg tablets and Claritin 10 mg tablets. References are separate from pharmacy inventory.

Start with Ollama to demonstrate model ranking:

```powershell
.\.venv\Scripts\python.exe -m backend.demo --port 8015 --ollama-model qwen2.5:3b
```

Open http://127.0.0.1:8015/ and use **Try customer**. The chat sends requests to customer-only `POST /api/medicine-chat`. The server retrieves candidates using supported product and use terms. Ollama can reorder the candidates, while the server supplies the summaries and citations. If the model is absent, times out, or returns an unusable ranking, the same reference results remain available. The panel labels the mode as **Ranked by local Ollama** or **Matched by label search**.

Try `Demo Saline` or `Can I take Claritin with my other medicine?` for the out-of-scope response. The chat provides general label information and directs personal medication questions to a pharmacist.

## Existing data and deployment scope

The demo launcher uses its own SQLite database. The normal FastAPI entry point still reads `DATABASE_URL` from the environment, with PostgreSQL supported by the existing SQLAlchemy configuration. Startup adds missing tables and nullable fields. Legacy rows keep their existing data and require explicit pharmacy attribution before they can appear in the shop-scoped catalogue or order queue. The demo checkout and fulfillment actions are enabled by the demo launcher. The local demo permits registration for all three roles. The regular `backend.main:app` entry point permits public customer registration only.

Use fictional records in this demo. Payments, refunds, delivery payouts and the customer-care number are simulated. Tracking shows order status with pickup and delivery map links. A live service would need a payment provider and reconciliation, verified pharmacy and pharmacist onboarding, regulated product classification, prescription and dispensing records, applicable service-area checks, secure patient-data handling, and a review of the rules for its launch jurisdictions. For India, consult the [CDSCO Drugs Rules](https://cdsco.gov.in/opencms/en/Acts-and-rules/Drugs-Rules/) and [doorstep delivery notification](https://cdsco.gov.in/opencms/resources/UploadCDSCOWeb/2022/drug_rules/DR_G.S.R.%20220%28E%29%20dt_26.03.2020_Doorstep%20delivery%20of%20the%20drugs%20by%20retail%20_Section%2026B.pdf).
