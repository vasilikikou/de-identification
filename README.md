# Greek Medical Report Anonymization

This repository provides three ways to anonymize Greek medical reports.

| | What it is                                                                                                                                        | Open it with |
| --- |---------------------------------------------------------------------------------------------------------------------------------------------------| --- |
| [**Anonymizer app**](#anonymizer-app) | Hand it one or a batch of reports and it returns them anonymized. No one checks the result in between.                                            | `Launch_Web_App_Mac.command` / `Launch_Web_App_Windows.bat` |
| [**Anonymization review tool**](#anonymization-review-tool) | One report at a time, with a person deciding. It marks what it finds, and the user accepts, rejects, corrects and adds before anything is masked. | `Launch_Review_Tool_Mac.command` / `Launch_Review_Tool_Windows.bat` |
| [**Colab notebook**](#notebook) | The anonymizer app without installing anything, in the browser.                                                                                   | [Open in Colab](https://colab.research.google.com/github/delta-icu/de-identification/blob/main/Run_Anonymization_Colab.ipynb) |

**Which one should you use?** If a user is going to read the report and
judge the result, that is the anonymization review tool. If you need a folder of reports
anonymized and will check them some other way, that is the anonymizer app.

Both run on the same model and the same rules and install the same way, so
[Setup](#setup) is done once; after that the only difference is which file you
double-click.

## Setup

Nothing is installed by hand: each tool does it the first time it runs.
You need internet access that first time, to fetch the packages and the model.
A suitable Python is found or set up for you; if that is not possible, the
launcher says what to install.

**Two steps:**

### 1. Get the files

Clone the repository:

```bash
git clone https://github.com/delta-icu/de-identification.git
```

or download the `.zip` from GitHub and extract it.

**On a Mac, prefer the clone.** macOS marks anything downloaded through a
browser as untrusted and blocks the launcher the first time it is opened. Files
from a clone are not marked, so nothing blocks. If you do use the `.zip`, see
[If macOS blocks the launcher](#if-macos-blocks-the-launcher) below.

### 2. Open the tool you want

Double-click the file for your tool and platform. The same file opens it every
time after that.

| Tool | Mac | Windows | Opens at |
| --- | --- | --- | --- |
| Anonymizer app | `Launch_Web_App_Mac.command` | `Launch_Web_App_Windows.bat` | `http://localhost:8501` |
| Anonymization review tool | `Launch_Review_Tool_Mac.command` | `Launch_Review_Tool_Windows.bat` | `http://localhost:8000` |

The launcher will:

- find or set up a suitable Python
- install the required packages the first time
- open the browser once the tool is ready

Typical times:

- first setup: about 5-15 minutes
- opening it after that: usually a few seconds
- first anonymization run: slower, because the model may need to be downloaded and loaded

### If macOS blocks the launcher

The first time, macOS says it "could not verify" the file. This is expected: it
is a script downloaded from the internet, and it has not been signed with an
Apple developer certificate. To allow it:

1. Double-click the launcher and dismiss the warning.
2. Open System Settings, then Privacy & Security.
3. Scroll down to Security. Next to "... was blocked", click Open Anyway.
4. Confirm, and enter your password or use Touch ID.

You only need to do this once, for each launcher you use.

To clear it from Terminal instead, from inside the project folder:

```bash
xattr -d com.apple.quarantine Launch_Review_Tool_Mac.command
```

Cloning the repository instead of downloading the `.zip` avoids this entirely.

### About `.doc` files

Older `.doc` files are converted automatically before anonymization.

One thing to know: on a Mac without LibreOffice, the conversion can leave out
headers and footers. If your reports keep the hospital name or the doctor's name
up there, either install [LibreOffice](https://www.libreoffice.org/download/) or
save the file as `.docx` in Word first, so nothing is missed.

## Anonymizer app

The anonymizer app:

- accepts `.docx`, `.doc`, `.txt`, or `.zip` files
- supports one or multiple reports
- shows the full anonymized output on screen
- lets you download a `.zip` file with the results

### How to use it

1. Choose the report type.
2. Keep the default mask token or change it.
3. Upload one or more `.docx`, `.doc`, or `.txt` files.
4. If you want to upload a whole folder, first compress it as a real `.zip` file and upload the `.zip`.
5. Click `Run anonymization`.
6. Review the anonymized output shown on screen.
7. Download the generated `.zip` file.

### Report types

- `Report with template and free text`: for reports with structured template fields and narrative text
- `Free-text-only report`: for reports that only contain narrative text

### Output

The downloaded `.zip` file contains:

- one anonymized text file for each report
- one `.json` metadata file for each report

## Anonymization review tool

The anonymizer can also be used the other way round: instead of handing back a
masked file, it marks what it found in a report and lets a doctor correct it.

### Overview

Double-click `Launch_Review_Tool_Mac.command`. The browser opens on an editor
with two modes:

- **Write**: type or paste a report
- **Review**: the text is locked; select any part of it and click a label to
  mark it by hand

A report can be loaded by dragging it onto the page or by *Open file*.
The accepted formats are `.docx`, `.doc`, `.txt` and a saved `.json`, which serves for resuming previous work.
There is also the *Template* option, which loads a blank Greek report.
*New* clears everything and starts again.

Besides the defined labels (Patient name, Clinician, Organisation, Location,
Patient ID, Phone, Date, Time, Age), a span can be labelled *Other* with a
short note saying why it is identifying information.

### How to use it

**1. Let the model go first.**

1. Load the report and press **Anonymize with AI**.
2. What it finds appears as dashed marks in the text, and in *To review* on the
   right. Accept one with a tick or reject it with a cross. Nothing is masked
   until you accept it.
3. Some of what it finds arrives **unclassified** - it can tell that something
   is personal information but not what kind - so pick a label for those when
   you accept them.
4. Add whatever it missed: switch to Review, select the text and click a label.
5. Remove anything wrong: click the mark and choose *Remove mark*.
6. Export when you are done. Note: Only the marks confirmed by you will be anonymized in the saved file(s).

**2. Mark first, then ask for help.**

If you have already marked part of the report when you press *Anonymize with
AI*, it compares what it found against what you marked and reports:

| | What it means |
| --- | --- |
| **Agreed with your marks** | You and the model marked the same span |
| **Agreed, partial overlap** | Overlapping, but not the same span - see below |
| **Your marks it missed** | The model found nothing there |
| **New suggestions** | Things you had not marked, waiting in *To review* |

Your own marks are never changed or removed by a run.

A **partial overlap** is shown in the report itself, so you can see the
disagreement rather than read about it:

- the model would mark **more** than you did: the extra span is highlighted and
  badged `+`, right next to your mark
- the model marked **less**: your mark is outlined in red and badged `≠`

Click either, or the entry in the panel, and choose **Keep mine** or **Switch
to model's**. Check the label after switching: a different span can be a
different kind of information, for example "Άρτας" (a Location) becomes "Γ.Ν. Άρτας"
(an Organisation).

### Threshold

The threshold slider trades recall against precision **for the model only** -
the regex rules are not affected by it. It starts at the value stored in the
model's own `final_config.json`, which is what the model was evaluated with,
and sending no value at all keeps that exact number rather than a rounded one.

### Without the model

The page also works with no model: if the weights are missing, or the service
is started with `GREEK_ANON_RULES_ONLY=1`, the regex rules still produce
suggestions and labelling by hand is unaffected.

### Export options: save the anonymization results

The two Word files and the `.txt` contain only the marks you confirmed.
Anything still sitting in *To review* is treated as rejected and stays in the
report, so clear the queue before exporting.

| Button | File | What it is |
| --- | --- | --- |
| **Marked .docx** | `<name>.marked.docx` | The report with every mark shaded in its label's colour and a key at the end. It still contains the patient data: this is the record of what was found, not the file to send on. |
| **Anonymized .docx** | `<name>.anon.docx` | The anonymized report, as a Word file. |
| **Anonymized .txt** | `<name>.anon.txt` | The anonymized report, as plain text. |
| **Report .json** | `<name>.review.json` | Everything: the report, every mark, the suggestions you rejected and the counts from the last run. Save this to carry on later or to keep as a record. |

### Coming back to a half-finished report

Save the `.json`, then open it again later with *Open file* or by dragging it
onto the page. You land back in Review with your marks drawn, exactly as you
left them.

The tool stores nothing itself, so that file is the only copy. It holds patient
data, as does `<name>.marked.docx` - keep both wherever patient files belong.

### What the `.json` records

Each span carries its `status` (confirmed, suggested or rejected), its `source`
- `doctor`, `model:xlmr`, or `rule:...` for the rule that found it - and
`agreed_by`, set when a mark made by hand was also found by a later run. The
interface calls every automatic finding "the model", since the difference is
not one a doctor can act on; the `.json` keeps it, because an evaluation can.

Together those tell apart what the model found, what it missed and what it
over-marked, so a pilot doubles as an evaluation without a separate annotation
round.

## The model

The app uses an XLM-R model fine-tuned on Greek ICU reports. It is downloaded
into `models/` the first time the app runs.

- Default: `xlmr_k40_s0_gold2_r2`, trained on 25 original and 40 synthetic
  reports. It masks the local hospital (ΠΓΝΙ) as well.
- The threshold and the word-snapping setting are read from the model's
  `final_config.json`, so they always match how the model was evaluated.
- Long reports are processed in overlapping windows of 512 tokens, so the
  whole report goes through the model.

To use another model, put its folder in `models/` and set the environment
variable `GREEK_ANON_MODEL` to the folder name before starting the app. The
first-release model is still available as `xlmr_phi_final`.

## Notebook

The notebook is available as an alternative option:

[Open in Colab](https://colab.research.google.com/github/delta-icu/de-identification/blob/main/Run_Anonymization_Colab.ipynb)

Inside Colab:

1. open the notebook
2. run the cells from top to bottom
3. upload your files
4. review the anonymized output
5. download the generated `.zip`
