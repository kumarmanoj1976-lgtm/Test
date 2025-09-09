"""
Streamlit Survey Agent
- Place your survey YAML as `survey.yaml` in the same folder.
- Run: pip install streamlit pyyaml pandas
- Run app: streamlit run streamlit_survey_agent.py

Supports:
- Question types: text, number, textarea, select, multiselect, radio, checkbox, date, rating (scale), boolean
- Basic validations (required, min/max, regex)
- Simple branching using Python-like conditions referencing answers as `answers['question_id']`
- Save responses to ./data/responses.csv and as individual JSON files under ./data/responses/

This is a flexible starting point — extend the renderer to match your YAML schema details.
"""

import streamlit as st
import yaml
import pandas as pd
import os
import json
import uuid
import re
import datetime
import ast

DATA_DIR = "data"
RESPONSES_CSV = os.path.join(DATA_DIR, "responses.csv")
RESPONSES_DIR = os.path.join(DATA_DIR, "responses")
SURVEY_FILE = "survey.yaml"

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(RESPONSES_DIR, exist_ok=True)

# --------------------- Utilities ---------------------

def load_survey(path=SURVEY_FILE):
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def safe_eval_condition(cond_str, answers):
    """
    Attempt to safely evaluate a Python-like boolean expression that references answers
    e.g. "answers['q1'] == 'Yes' and int(answers.get('q2',0)) > 2"

    This implementation uses ast to parse and allow only a small set of nodes.
    If parsing fails, fallback to False.
    """
    try:
        tree = ast.parse(cond_str, mode="eval")
    except Exception:
        return False

    allowed_nodes = (
        ast.Expression, ast.BoolOp, ast.BinOp, ast.UnaryOp, ast.Compare,
        ast.Name, ast.Load, ast.Constant, ast.Call, ast.Subscript, ast.Index,
        ast.Str, ast.Num, ast.List, ast.Tuple, ast.Dict, ast.Attribute
    )

    for node in ast.walk(tree):
        if not isinstance(node, allowed_nodes):
            return False
        # disallow attribute access except on safe objects
        if isinstance(node, ast.Attribute):
            return False
        if isinstance(node, ast.Name):
            if node.id not in ("answers",):
                return False
                

    # safe eval environment
    safe_globals = {"__builtins__": None}
    safe_locals = {"answers": answers, "int": int, "float": float, "len": len, "str": str}
    try:
        return bool(eval(compile(tree, filename="", mode="eval"), safe_globals, safe_locals))
    except Exception:
        return False


def validate_answer(ans, q):
    """
    q expected to be a dict with optional keys: required, type, min, max, regex
    Returns (ok:bool, message:str)
    """
    if q.get("required") and (ans is None or ans == "" or (isinstance(ans, list) and len(ans)==0)):
        return False, "This question is required."

    qtype = q.get("type")
    if qtype in ("number", "rating") and ans not in (None, ""):
        try:
            val = float(ans)
        except Exception:
            return False, "Please enter a numeric value."
        if "min" in q and val < float(q["min"]):
            return False, f"Value must be >= {q['min']}"
        if "max" in q and val > float(q["max"]):
            return False, f"Value must be <= {q['max']}"

    if "regex" in q and ans not in (None, ""):
        pattern = q["regex"]
        if isinstance(ans, list):
            check = all(re.match(pattern, str(a)) for a in ans)
        else:
            check = re.match(pattern, str(ans))
        if not check:
            return False, q.get("regex_message", "Invalid format.")

    return True, ""

# --------------------- Rendering ---------------------

def render_question(q, answers):
    qid = q.get("id") or q.get("name") or str(uuid.uuid4())
    label = q.get("label") or q.get("text") or qid
    qtype = q.get("type", "text")
    help_text = q.get("help") or q.get("hint")
    default = answers.get(qid, q.get("default"))

    # show label
    if q.get("required"):
        label_display = f"{label} *"
    else:
        label_display = label

    # Choose widget by type
    if qtype in ("text", "string"):
        ans = st.text_input(label_display, value=default or "", help=help_text, key=qid)
    elif qtype in ("textarea", "longtext"):
        ans = st.text_area(label_display, value=default or "", help=help_text, key=qid)
    elif qtype in ("number", "numeric"):
        try:
            val = float(default) if default not in (None, "") else None
        except Exception:
            val = None
        ans = st.number_input(label_display, value=val if val is not None else 0.0, help=help_text, key=qid)
    elif qtype in ("select", "dropdown", "radio"):
        choices = q.get("choices", [])
        if not choices:
            choices = q.get("options", [])
        ans = st.selectbox(label_display, options=choices, index=choices.index(default) if default in choices else 0, help=help_text, key=qid)
    elif qtype in ("multiselect", "checkboxes"):
        choices = q.get("choices", []) or q.get("options", [])
        ans = st.multiselect(label_display, options=choices, default=default or [], help=help_text, key=qid)
    elif qtype == "date":
        dflt = None
        if default:
            try:
                dflt = datetime.datetime.fromisoformat(default).date()
            except Exception:
                dflt = None
        ans = st.date_input(label_display, value=dflt or datetime.date.today(), help=help_text, key=qid)
    elif qtype == "boolean":
        ans = st.checkbox(label_display, value=bool(default), key=qid)
    elif qtype == "rating":
        minv = int(q.get("min", 1))
        maxv = int(q.get("max", 5))
        ans = st.slider(label_display, min_value=minv, max_value=maxv, value=int(default) if default not in (None,"") else minv, help=help_text, key=qid)
    else:
        # fallback to text
        ans = st.text_input(label_display, value=default or "", help=help_text, key=qid)

    return qid, ans

# --------------------- App ---------------------

def main():
    st.set_page_config(page_title="Survey Agent", layout="centered")
    st.title("Survey Agent")

    # sidebar
    st.sidebar.header("Survey Controls")
    uploaded = st.sidebar.file_uploader("Upload survey YAML", type=["yaml", "yml"])
    if uploaded is not None:
        survey = yaml.safe_load(uploaded.read())
    else:
        try:
            survey = load_survey()
        except FileNotFoundError:
            st.error(f"No {SURVEY_FILE} found. Upload a YAML in the sidebar or place a file named {SURVEY_FILE}.")
            st.stop()

    st.sidebar.markdown("---")
    if st.sidebar.button("Reset answers"):
        for k in list(st.session_state.keys()):
            if k.startswith("q_") or k in ("answers",):
                del st.session_state[k]
        st.rerun()

    # show survey metadata
    meta = survey.get("schema_metadata", {}) if isinstance(survey, dict) else {}
    st.sidebar.write(f"**Survey:** {meta.get('description','(no description)')} ")

    # initialize answers dict in session state
    if "answers" not in st.session_state:
        st.session_state["answers"] = {}

    answers = st.session_state["answers"]

    # load question list from common places in schema
    questions = []
    if isinstance(survey, dict):
        # try common keys
        if "questions" in survey:
            questions = survey["questions"]
        elif "flow" in survey:
            questions = survey["flow"]
        elif "items" in survey:
            questions = survey["items"]
        else:
            # flatten any top-level with list of dicts
            for v in survey.values():
                if isinstance(v, list) and v and isinstance(v[0], dict):
                    questions = v
                    break

    if not questions:
        st.warning("No questions found in YAML. Ensure there's a `questions:` or `flow:` list of question objects.")
        st.stop()

    st.write(f"**{len(questions)} questions loaded**")

    # iterate and render
    for q in questions:
        # determine visibility using conditions (if any)
        visible = True
        cond = q.get("visible_if") or q.get("condition") or q.get("show_if")
        if cond:
            # if condition is dict style {"when": "q1", "is": "Yes"}
            if isinstance(cond, dict):
                when = cond.get("when")
                isval = cond.get("is")
                if when:
                    visible = answers.get(when) == isval
                else:
                    visible = False
            elif isinstance(cond, str):
                visible = safe_eval_condition(cond, answers)
            else:
                visible = False

        if not visible:
            continue

        qid, ans = render_question(q, answers)
        # save into answers
        answers[qid] = ans

        # validate
        ok, msg = validate_answer(ans, q)
        if not ok:
            st.warning(f"Validation: {msg}")

    # Submit button
    st.markdown("---")
    col1, col2 = st.columns([1,3])
    with col1:
        if st.button("Submit"):
            # final validation pass
            all_ok = True
            messages = []
            for q in questions:
                qid = q.get("id") or q.get("name")
                if not qid:
                    continue
                ok, msg = validate_answer(answers.get(qid), q)
                if not ok:
                    all_ok = False
                    messages.append(f"{q.get('label', qid)}: {msg}")

            if not all_ok:
                st.error("Cannot submit — please fix validation errors:\n" + "\n".join(messages))
            else:
                # persist
                rid = str(uuid.uuid4())
                timestamp = datetime.datetime.utcnow().isoformat()
                record = {**answers, "_id": rid, "_submitted_at": timestamp}
                # append to CSV
                df = pd.DataFrame([record])
                if os.path.exists(RESPONSES_CSV):
                    df.to_csv(RESPONSES_CSV, mode='a', header=False, index=False)
                else:
                    df.to_csv(RESPONSES_CSV, index=False)
                # save JSON
                with open(os.path.join(RESPONSES_DIR, f"{rid}.json"), "w", encoding="utf-8") as f:
                    json.dump(record, f, ensure_ascii=False, indent=2, default=str)

                st.success("Response submitted — thank you!")
                st.balloons()
                # clear session answers for a fresh run
                st.session_state["answers"] = {}
                st.experimental_rerun()

    with col2:
        st.write("Click Submit to save responses to disk.")

    # admin view (toggle)
    st.sidebar.markdown("---")
    if st.sidebar.checkbox("Show collected responses (admin)"):
        if os.path.exists(RESPONSES_CSV):
            df = pd.read_csv(RESPONSES_CSV)
            st.dataframe(df)
            st.markdown(f"Download responses folder: `{RESPONSES_DIR}`")
        else:
            st.info("No responses collected yet.")


if __name__ == '__main__':
    main()
