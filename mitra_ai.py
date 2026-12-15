#!/usr/bin/env python3
"""
Mitra AI - virtual hospital reception robot.
Single-file project: NLP engine + SQLite knowledge base + HTTP API + web UI.
Requires Python 3.9+ and nothing else (standard library only).

Run:   python mitra_ai.py            (opens http://127.0.0.1:8000)
       python mitra_ai.py --port 9000 --no-browser
       python mitra_ai.py --selftest (runs sample conversations in the terminal)
"""
import difflib, hashlib, json, os, random, re, sqlite3, sys, threading, time, traceback, webbrowser
from contextlib import closing
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOSPITAL = "Mitra General Hospital"
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mitra.db")
FLN = ["Ground Floor", "1st Floor", "2nd Floor", "3rd Floor"]
ORD = {1: "first", 2: "second", 3: "third", 4: "fourth"}
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
SERVICE = {"RAD", "LAB", "PHA", "BIL"}  # service desks: a mention means "take me there"
SID_RE = re.compile(r"^[A-Za-z0-9_-]{6,64}$")

# ----------------------------------------------------------------------------
# 1. SAMPLE HOSPITAL DATA (seeded into SQLite on first run)
# ----------------------------------------------------------------------------
# code, name, floor, slot(0-3 along corridor), room, open, close, aliases, description, phone
DEPTS = [
 ("EMR", "Emergency", 0, 0, "G-01", 0, 24, "emergency,er,casualty,accident and emergency,trauma", "Immediate care for life-threatening illness and injury.", "ext. 100"),
 ("RAD", "Radiology (X-ray)", 0, 1, "G-12", 7, 21, "x ray,xray,radiology,scan,ct,mri,ultrasound,sonography,imaging", "X-ray, CT, MRI and ultrasound imaging.", "ext. 112"),
 ("PHA", "Pharmacy", 0, 2, "G-20", 8, 22, "pharmacy,medicine,medicines,chemist,drug store,prescription,drugs", "Dispensing of prescriptions and over-the-counter medicines.", "ext. 120"),
 ("BIL", "Billing & Registration", 0, 3, "G-25", 8, 18, "billing,bill,registration,register,insurance,payment,cashier,new patient", "New patient registration, appointments, insurance and payments.", "ext. 125"),
 ("LAB", "Laboratory", 1, 0, "1-05", 6, 19, "lab,laboratory,blood test,blood tests,urine test,sample,pathology,test results,lab results,malaria test,blood sugar,cholesterol test", "Blood, urine and other diagnostic tests. Results within 24 hours.", "ext. 130"),
 ("GEN", "General Medicine (Consultation Rooms)", 1, 1, "1-10 to 1-18", 8, 17, "general medicine,consultation,consultation room,consultation rooms,consult,opd,outpatient,general physician,gp,checkup,check up", "General practitioners for check-ups and common illnesses.", "ext. 210"),
 ("PED", "Pediatrics", 1, 2, "1-20", 8, 17, "pediatrics,paediatrics,pediatric,paediatric,children ward,child doctor", "Care for babies, children and teenagers, including vaccinations.", "ext. 220"),
 ("CAR", "Cardiology", 1, 3, "1-30", 8, 17, "cardiology,cardiologist,heart clinic,heart doctor", "Heart and blood pressure care, ECG and echocardiography.", "ext. 230"),
 ("ORT", "Orthopedics", 2, 0, "2-05", 8, 17, "orthopedics,orthopaedics,orthopedic,orthopaedic,bone clinic,bone doctor", "Bones, joints, muscles and sports injuries.", "ext. 310"),
 ("ENT", "ENT (Ear, Nose & Throat)", 2, 1, "2-12", 8, 17, "ent,ear nose throat,ear nose and throat", "Ear, nose and throat conditions, hearing tests.", "ext. 320"),
 ("DER", "Dermatology", 2, 2, "2-20", 8, 17, "dermatology,dermatologist,skin clinic,skin doctor", "Skin, hair and nail conditions.", "ext. 330"),
 ("GAS", "Gastroenterology", 2, 3, "2-30", 8, 17, "gastroenterology,gastroenterologist,gastro,stomach doctor", "Stomach, bowel and liver conditions.", "ext. 340"),
 ("NEU", "Neurology", 3, 0, "3-05", 8, 17, "neurology,neurologist,brain doctor", "Brain, spine and nerve conditions.", "ext. 410"),
 ("OPH", "Ophthalmology (Eye Clinic)", 3, 1, "3-12", 8, 17, "ophthalmology,ophthalmologist,eye clinic,eye doctor,eye department,optician", "Eye tests, vision problems and eye surgery.", "ext. 420"),
 ("GYN", "Obstetrics & Gynecology", 3, 2, "3-20", 8, 17, "gynecology,gynaecology,obstetrics,maternity,antenatal clinic,womens health", "Pregnancy, childbirth and women's health.", "ext. 430"),
 ("DEN", "Dental Clinic", 3, 3, "3-30", 8, 17, "dentistry,dental,dentist,dental clinic", "Check-ups, fillings, extractions and oral care.", "ext. 440"),
]
DOCTORS = [  # name, dept, specialty, days, room
 ("Dr. Amina Wanjiru", "GEN", "General Physician", "Mon,Tue,Wed,Thu,Fri", "1-10"),
 ("Dr. Samuel Otieno", "GEN", "Family Medicine", "Mon,Wed,Fri,Sat", "1-12"),
 ("Dr. Priya Nair", "PED", "Pediatrician", "Mon,Tue,Thu,Fri,Sat", "1-20"),
 ("Dr. David Kamau", "CAR", "Cardiologist", "Mon,Tue,Wed,Thu", "1-30"),
 ("Dr. Fatuma Hassan", "ORT", "Orthopedic Surgeon", "Mon,Wed,Thu,Fri", "2-05"),
 ("Dr. Michael Njoroge", "ENT", "ENT Specialist", "Tue,Wed,Thu,Sat", "2-12"),
 ("Dr. Grace Achieng", "DER", "Dermatologist", "Mon,Tue,Fri", "2-20"),
 ("Dr. Rahul Mehta", "GAS", "Gastroenterologist", "Mon,Tue,Wed,Fri", "2-30"),
 ("Dr. Linda Mwangi", "NEU", "Neurologist", "Tue,Thu,Fri", "3-05"),
 ("Dr. Omar Abdi", "OPH", "Ophthalmologist", "Mon,Wed,Thu,Fri", "3-12"),
 ("Dr. Sarah Kiptoo", "GYN", "Obstetrician & Gynecologist", "Mon,Tue,Wed,Thu,Fri", "3-20"),
 ("Dr. Peter Mutua", "DEN", "Dentist", "Mon,Tue,Thu,Fri,Sat", "3-30"),
 ("Dr. Esther Njeri", "RAD", "Radiologist", "Mon,Tue,Wed,Thu,Fri,Sat", "G-12"),
 ("Dr. John Karanja", "EMR", "Emergency Physician", "Mon,Tue,Wed,Thu,Fri,Sat,Sun", "G-01"),
 ("Dr. Ibrahim Yusuf", "LAB", "Pathologist", "Mon,Tue,Wed,Thu,Fri", "1-05"),
]
# Symptom knowledge: keyword[:weight]. Multi-word phrases default to weight 1.5, single words to 1.0.
SYMPTOMS = {
 "GEN": "fever,feverish,high temperature,cold,flu,cough,tired,fatigue,weak,weakness,body ache,chills,sweating,weight loss,headache:1.2,dizzy:0.6,dizziness:0.6,malaise,sick:0.4",
 "CAR": "chest pain:1,chest tightness,palpitations,palpitation,heart,blood pressure,hypertension,shortness of breath:2,breathless,swollen ankles",
 "ORT": "bone,bones,fracture,fractured,broken,joint,joints,knee,back pain,shoulder,sprain,sprained,twisted ankle,ankle,muscle pain,neck pain,hip,arthritis,wrist,elbow",
 "ENT": "ear,ears,earache,hearing,throat,sore throat,tonsils,tonsil,nose,sinus,blocked nose,runny nose,hoarse,swallowing",
 "DER": "skin,rash,itch,itchy,itching,acne,eczema,allergy,hives,pimples,hair loss,fungal,sunburn,mole",
 "GAS": "stomach,stomachache,abdominal,abdomen,vomit,vomiting,diarrhea,diarrhoea,constipation,heartburn,acidity,indigestion,bloating,jaundice,nausea,gastric,belly",
 "NEU": "headache:1,migraine:2,numbness,tingling,seizure,tremor,memory loss,nerve,confusion,head hurts:2,head aching:2,paralysis",
 "OPH": "eye,eyes,vision,blurry vision,blurred vision,red eye,eyesight,watery eyes,double vision",
 "GYN": "pregnant,pregnancy,period,periods,menstrual,missed period,pelvic,breast,antenatal,menopause",
 "DEN": "tooth,teeth,toothache,gum,gums,cavity,jaw,wisdom tooth",
 "PED": "child,children,baby,infant,toddler,newborn,my son,my daughter,my kid,vaccination,vaccine,immunization",
}
FAQ = [  # topic, keywords, answer
 ("visiting", "visiting,visitor,visitors,visit hours", "Visiting hours are 10:00-12:00 and 16:00-19:00 every day. Two visitors per patient at a time, and children under 12 are not allowed on the wards."),
 ("parking", "parking,car park,park my car", "Parking is in the basement levels P1 and P2. The first 30 minutes are free, then KES 100 per hour. Disabled bays are next to the main entrance."),
 ("wifi", "wifi,wi fi,internet", "Free Wi-Fi: connect to MitraGuest. No password is needed."),
 ("cafe", "cafeteria,cafe,canteen,restaurant,coffee,food", "Mitra Cafe is on the Ground Floor next to the Pharmacy, open 06:30-21:00."),
 ("appointment", "appointment,appointments,book,booking,schedule", "You can book an appointment at Billing & Registration (Ground Floor, G-25), or call +254 20 555 0100. Tell me your symptoms and I will suggest the right department first."),
 ("restroom", "restroom,restrooms,toilet,toilets,bathroom,washroom", "Restrooms are beside the elevators on every floor. Accessible restrooms are on the Ground Floor near Reception."),
 ("access", "wheelchair,accessible,disabled,mobility", "Wheelchairs are free at Reception and the main entrance. All floors are reachable by elevator, and staff will gladly assist you."),
 ("contact", "contact,phone number,telephone,email,switchboard", "Main switchboard: +254 20 555 0100. Emergency line: ext. 100. Email: care@mitrageneral.example."),
 ("bring", "what to bring,documents,national id,bring with me", "Please bring a national ID or passport, your insurance card if you have one, and any previous medical records or prescriptions."),
]
DEMO_POOL = [("directions", "RAD", "Where is the X-ray room?"), ("directions", "PHA", "Where is the pharmacy?"),
 ("directions", "LAB", "Where is the laboratory?"), ("symptoms", "GEN", "I have a fever and cough"),
 ("symptoms", "GAS", "I have stomach pain and vomiting"), ("symptoms", "ORT", "My knee hurts after a fall"),
 ("hours", "PHA", "What time does the pharmacy close?"), ("faq", None, "What are the visiting hours?"),
 ("doctors", "CAR", "Is the cardiologist available?"), ("greeting", None, "Hello"), ("symptoms", "DER", "I have a skin rash"),
 ("directions", "GEN", "Where are the consultation rooms?"), ("symptoms", "DEN", "I have a toothache"),
 ("directions", "LAB", "I need a blood test"), ("emergency", "EMR", "I have severe chest pain")]

# ----------------------------------------------------------------------------
# 2. DATABASE
# ----------------------------------------------------------------------------
def db():
    c = sqlite3.connect(DB_PATH, timeout=10)
    c.row_factory = sqlite3.Row
    return c

def init_db():
    with closing(db()) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS departments(code TEXT PRIMARY KEY, name TEXT, floor INT, slot INT, room TEXT,
            open_h INT, close_h INT, aliases TEXT, description TEXT, phone TEXT);
        CREATE TABLE IF NOT EXISTS doctors(name TEXT, code TEXT, specialty TEXT, days TEXT, room TEXT);
        CREATE TABLE IF NOT EXISTS symptom_rules(code TEXT, keyword TEXT, weight REAL);
        CREATE TABLE IF NOT EXISTS faq(topic TEXT, keywords TEXT, answer TEXT);
        CREATE TABLE IF NOT EXISTS chats(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, sid TEXT, message TEXT,
            intent TEXT, dept TEXT, urgency TEXT, ms INT);
        CREATE INDEX IF NOT EXISTS idx_chats_ts ON chats(ts);""")
        if not c.execute("SELECT 1 FROM departments").fetchone():
            c.executemany("INSERT INTO departments VALUES(?,?,?,?,?,?,?,?,?,?)", DEPTS)
            c.executemany("INSERT INTO doctors VALUES(?,?,?,?,?)", DOCTORS)
            c.executemany("INSERT INTO faq VALUES(?,?,?)", FAQ)
            for code, s in SYMPTOMS.items():
                for k in s.split(","):
                    k, _, w = k.partition(":")
                    c.execute("INSERT INTO symptom_rules VALUES(?,?,?)", (code, k.strip(), float(w) if w else (1.5 if " " in k else 1.0)))
        if not c.execute("SELECT 1 FROM chats").fetchone():  # demo history so the dashboard is not empty
            rnd, now = random.Random(7), datetime.now()
            for _ in range(70):
                intent, dept, msg = rnd.choice(DEMO_POOL)
                if intent == "emergency" and rnd.random() < 0.7: continue
                ts = (now - timedelta(minutes=rnd.randint(1, 720))).strftime("%Y-%m-%d %H:%M:%S")
                c.execute("INSERT INTO chats(ts,sid,message,intent,dept,urgency,ms) VALUES(?,?,?,?,?,?,?)",
                          (ts, "demo%02d" % rnd.randint(1, 25), msg, intent, dept, "emergency" if intent == "emergency" else "routine", rnd.randint(2, 9)))
        c.commit()

KB = {"depts": {}, "rules": [], "docs": [], "faq": []}
SESS, HITS, LOCK = {}, {}, threading.Lock()

def load_kb():
    with closing(db()) as c:
        KB["depts"] = {r["code"]: dict(r) for r in c.execute("SELECT * FROM departments ORDER BY floor, slot")}
        for d in KB["depts"].values():
            d["alias_list"] = [a.strip() for a in d["aliases"].split(",")]
        KB["rules"] = [(r["code"], r["keyword"], r["weight"]) for r in c.execute("SELECT * FROM symptom_rules")]
        KB["docs"] = [dict(r) for r in c.execute("SELECT * FROM doctors")]
        KB["faq"] = [dict(r) for r in c.execute("SELECT * FROM faq")]

# ----------------------------------------------------------------------------
# 3. NLP ENGINE  (normalisation, fuzzy keyword matching, weighted scoring, context)
# ----------------------------------------------------------------------------
RED = [r"\bchest pain\b", r"\bheart attack\b", r"\b(can'?t|cannot|unable to) breathe\b",
       r"\b(difficulty|trouble|struggling)( in| to)? breath(ing|e)\b|\bshort(ness)? of breath\b|\bnot breathing\b",
       r"\bunconscious\b|\bpassed out\b|\bcollapsed\b|\bunresponsive\b",
       r"\b(severe|heavy|heavily) bleeding\b|\bbleeding (heavily|badly)\b|\bwon'?t stop bleeding\b",
       r"\bstroke\b|\bface drooping\b|\bslurred speech\b", r"\bseizure\b|\bconvulsion", r"\boverdose\b|\bpoison",
       r"\bsuicid|\bkill myself\b|\bend my life\b|\bwant to die\b", r"\bchoking\b|\bdrowning\b|\bsnake ?bite\b|\bambulance\b"]
DIRCUE = r"\b(where|directions?|way to|how (do|can|to) (i |we )?(get|go|reach|find)|find|locate|located|location|take me|show me|guide|navigate|which floor|what floor|route|which room)\b"
HOURCUE = r"\b(open|opens|opening|close|closes|closing|hours|timings?|what time|working hours)\b"
DOCCUE = r"\b(doctors?|dr|specialists?|physicians?|surgeons?|who)\b"
PRON = r"\b(it|its|there|their|that (department|place|room))\b"
CHIPS = ["Where is the X-ray room?", "I have a fever and headache", "Pharmacy opening hours", "Where is the laboratory?",
         "Which doctors are on duty today?", "What are the visiting hours?"]

def norm(s):
    s = s.lower().replace("\u2019", "'").replace("-", " ")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9' ]+", " ", s)).strip()

def kw_match(kw, t, toks):
    """Phrase match, or token match tolerant of plurals/-ing/-ed and small typos."""
    if " " in kw:
        return re.search(r"\b" + re.escape(kw) + r"\b", t) is not None
    for tok in toks:
        if tok == kw or tok in (kw + "s", kw + "es", kw + "ed", kw + "ing"):
            return True
        if len(kw) >= 5 and len(tok) >= 5 and tok[0] == kw[0] and difflib.SequenceMatcher(None, tok, kw).ratio() >= 0.85:
            return True
    return False

def score_symptoms(t):
    toks, sc, hits = t.split(), {}, []
    for code, kw, w in KB["rules"]:
        if kw_match(kw, t, toks):
            sc[code] = sc.get(code, 0) + w
            hits.append(kw)
    return sc, hits

def find_dept(t, toks):
    best, bl = None, 0
    for d in KB["depts"].values():
        for a in d["alias_list"]:
            if len(a) > bl and kw_match(a, t, toks):
                best, bl = d, len(a)
    return best

def find_doctor(toks):
    for d in KB["docs"]:
        for part in re.sub(r"^dr\.? ", "", d["name"].lower()).split():
            if len(part) >= 4 and part in toks:
                return d

def how(d):
    if d["floor"] == 0:
        return {0: "From Reception, turn left at the main corridor. It is the second door on your left.",
                1: "From Reception, turn left at the main corridor. It is the first door on your left.",
                2: "From Reception, go straight ahead. It is directly in front of you.",
                3: "From Reception, turn right at the main corridor. It is the first door on your right."}[d["slot"]]
    return ("Take the elevator next to Reception up to the %s. Turn left out of the elevator; it is the %s door on your right."
            % (FLN[d["floor"]], ORD[4 - d["slot"]]))

def dview(d):
    now, o, c = datetime.now(), d["open_h"], d["close_h"]
    wait = 0 if d["code"] == "EMR" else 4 + int(hashlib.md5(("%s%s%d" % (d["code"], now.strftime("%Y%m%d%H"), now.minute // 10)).encode()).hexdigest(), 16) % 26
    return {"code": d["code"], "name": d["name"], "floor": d["floor"], "floor_label": FLN[d["floor"]], "slot": d["slot"],
            "room": d["room"], "hours": "24 hours" if (o, c) == (0, 24) else "%02d:00-%02d:00" % (o, c),
            "open_now": o <= now.hour < c, "open_h": o, "wait": wait, "phone": d["phone"], "description": d["description"], "directions": how(d)}

def R(reply, intent, emotion="happy", dept=None, recs=None, urgency="routine", chips=None):
    return {"reply": reply, "intent": intent, "emotion": emotion, "department": dview(dept) if dept else None,
            "recommendations": [{"department": dview(KB["depts"][c]), "confidence": p} for c, p in (recs or [])],
            "urgency": urgency, "chips": chips or []}

def short(d): return d["name"].split(" (")[0]
def today(): return DAYS[datetime.now().weekday()]
def tod(): h = datetime.now().hour; return "Good morning" if h < 12 else "Good afternoon" if h < 18 else "Good evening"

def emergency(t, ctx):
    d = KB["depts"]["EMR"]; ctx["last"] = "EMR"
    if re.search(r"suicid|kill myself|end my life|want to die", t):
        msg = ("I am really sorry you are going through this, and I am glad you told me. You deserve support right now. Please come to the "
               "Emergency Department (Ground Floor, room G-01) or tell any staff member, and someone will stay with you. If you are not at the hospital, please call your local emergency number.")
    else:
        msg = ("This sounds serious, so please do not wait. Go to the Emergency Department now: Ground Floor, room G-01, or call ext. 100. "
               "If you cannot walk, tell any staff member and we will bring help to you immediately.")
    return R(msg, "emergency", "alert", d, [("EMR", 100)], "emergency", ["Show me the way to Emergency"])

def rank(sc):
    tot = sum(sc.values()) or 1
    return [(c, round(100 * s / tot)) for c, s in sorted(sc.items(), key=lambda x: -x[1])][:3]

def symptoms_response(t, ctx, duration=None, age=None):
    if any(re.search(r, t) for r in RED):
        return emergency(t, ctx)
    sc, hits = score_symptoms(t)
    if age == "child": sc["PED"] = sc.get("PED", 0) + 2
    soon = bool(re.search(r"\b(severe|unbearable|worst|sudden|suddenly|high fever|getting worse|persistent|blood|bleeding)\b", t)) or duration in ("week", "weeks")
    urg = "soon" if soon else "routine"
    recs = rank(sc) if sc else [("GEN", 100)]
    top = KB["depts"][recs[0][0]]; ctx["last"] = top["code"]
    seen = ", ".join(dict.fromkeys(hits[:4])) if hits else "your description"
    msg = "Based on what you told me (%s), the best place to start is %s on the %s, room %s." % (seen, short(top), FLN[top["floor"]], top["room"])
    if len(recs) > 1:
        msg += " You could also consider %s." % " or ".join(short(KB["depts"][c]) for c, _ in recs[1:])
    msg += (" Because your symptoms sound significant, please be seen today and tell Registration it is urgent." if soon
            else " A routine consultation should be suitable.")
    msg += " I am an AI assistant, not a doctor, so please follow the advice of our clinical staff."
    out = R(msg, "symptoms", "happy", None, recs, urg, ["How do I get there?", "Which doctors are there?", "I have another symptom"])
    out["department"] = out["recommendations"][0]["department"]
    out["matched"] = hits
    return out

def understand(text, sid):
    ctx = SESS.setdefault(sid, {"last": None, "name": None})
    if len(SESS) > 5000: SESS.clear()
    t = norm(text); toks = t.split()
    if any(re.search(r, t) for r in RED): return emergency(t, ctx)
    m = re.search(r"\b(?:my name is|call me)\s+([a-z]{2,20})\b", t)
    if m:
        ctx["name"] = m.group(1).title()
        return R("Nice to meet you, %s! How can I help you today?" % ctx["name"], "greeting", chips=CHIPS)
    if re.search(r"\b(hi|hello|hey|hola|greetings|howdy|good (morning|afternoon|evening))\b", t) and len(toks) <= 5:
        who = (", " + ctx["name"]) if ctx["name"] else ""
        return R("%s%s! I am Mitra, the virtual reception assistant at %s. I can guide you to any department, "
                 "suggest where to go based on your symptoms, and answer questions about the hospital. What do you need?" % (tod(), who, HOSPITAL), "greeting", chips=CHIPS)
    if re.search(r"\b(thanks|thank you|thx|cheers|appreciate)\b", t):
        return R("You are most welcome! Is there anything else I can help you with?", "thanks", chips=CHIPS[:3])
    if re.search(r"\b(bye|goodbye|see you|farewell)\b", t) and len(toks) <= 5:
        return R("Goodbye, and take care! I hope you feel better soon.", "bye")
    if re.search(r"\b(who are you|what are you|your name|what can you do|help|what do you do|introduce)\b", t):
        return R("I am Mitra, an AI reception robot. I can show you the way to the X-ray room, laboratory, pharmacy, consultation rooms and "
                 "every other department, recommend a department from your symptoms, tell you opening hours and which doctors are on duty, and answer visitor questions.",
                 "about", chips=CHIPS)
    sc, hits = score_symptoms(t)
    doc = find_doctor(toks)
    if doc:
        d = KB["depts"][doc["code"]]; ctx["last"] = d["code"]; on = today() in doc["days"].split(",")
        return R("%s (%s) consults in room %s, %s, on the %s. %s" % (doc["name"], doc["specialty"], doc["room"], short(d), FLN[d["floor"]],
                 "On duty today." if on else "Not on duty today; available " + doc["days"].replace(",", ", ") + "."), "doctors", dept=d,
                 chips=["How do I get there?", "What are its opening hours?"])
    dept = find_dept(t, toks)
    cue, hcue, dcue = re.search(DIRCUE, t), re.search(HOURCUE, t), re.search(DOCCUE, t)
    if not dept and ctx["last"] and re.search(PRON, t) and (cue or hcue or dcue):
        dept = KB["depts"][ctx["last"]]
    if dept and (cue or hcue or dcue or not sc or dept["code"] in SERVICE):
        ctx["last"] = dept["code"]; v = dview(dept)
        if hcue:
            msg = "%s is open %s, and it is %s right now." % (short(dept), v["hours"], "open" if v["open_now"] else "closed (it opens at %02d:00)" % dept["open_h"])
            return R(msg, "hours", dept=dept, chips=["How do I get there?", "Which doctors are there?"])
        if dcue:
            ds = sorted([x for x in KB["docs"] if x["code"] == dept["code"]], key=lambda x: today() not in x["days"])
            lst = "; ".join("%s (%s, room %s) - %s" % (x["name"], x["specialty"], x["room"], "on duty today" if today() in x["days"] else "next: " + x["days"].split(",")[0]) for x in ds)
            return R("Doctors at %s: %s." % (short(dept), lst), "doctors", dept=dept, chips=["How do I get there?", "What are its opening hours?"])
        msg = "%s is on the %s, room %s. %s" % (short(dept), v["floor_label"], dept["room"], v["directions"])
        if not v["open_now"]: msg += " Note: it is closed right now and opens at %02d:00." % dept["open_h"]
        return R(msg, "directions", dept=dept, chips=["What are its opening hours?", "Which doctors are there?", "I have a fever and cough"])
    if sc:
        return symptoms_response(t, ctx)
    if re.search(r"\b(see|need|consult|visit|meet)\b.*\bdoctor\b", t):
        return R("I can help you reach the right doctor. Tell me your symptoms, or go straight to General Medicine on the 1st Floor for a general consultation.",
                 "symptoms", "thinking", KB["depts"]["GEN"], chips=["I have a fever and headache", "I have a skin rash", "I have stomach pain"])
    for f in KB["faq"]:
        if any(kw_match(k.strip(), t, toks) for k in f["keywords"].split(",")):
            return R(f["answer"], "faq", chips=CHIPS[:3])
    if hcue:
        return R("Outpatient clinics are open 08:00-17:00. The Laboratory runs 06:30-19:00, the Pharmacy until 22:00, and Emergency is open 24 hours. Ask about a specific department for exact times.", "hours", chips=["Pharmacy opening hours"])
    if dcue and re.search(r"\b(available|on duty|today|working)\b", t):
        on = [x for x in KB["docs"] if today() in x["days"].split(",")]
        return R("%d doctors are on duty today, including %s. Name a department to see who works there." % (len(on), "; ".join("%s (%s)" % (x["name"], x["specialty"]) for x in on[:5])), "doctors", chips=["Cardiology doctors", "Pediatrics doctors"])
    if cue:
        return R("I would be happy to guide you. Which department or room are you looking for? For example: X-ray, laboratory, pharmacy or consultation rooms.", "clarify", "thinking", chips=CHIPS[:4])
    if re.search(r"\b(pain|hurts?|ache|aching|unwell|ill|sick|feel|feeling|symptoms?)\b", t):
        return R("I am sorry you are not feeling well. Could you tell me where it hurts or what symptoms you have, such as fever, cough, stomach pain or a skin rash? Then I can point you to the right department.",
                 "clarify", "thinking", chips=["I have a fever and cough", "I have stomach pain", "My eyes are red and itchy"])
    return R("I am sorry, I did not quite understand that. I can help with directions, opening hours, doctors, visitor information, and choosing a department from your symptoms.", "fallback", "neutral", chips=CHIPS)

# ----------------------------------------------------------------------------
# 4. API LAYER (validation, logging, dashboard)
# ----------------------------------------------------------------------------
class ApiError(Exception):
    def __init__(self, status, code, msg): super().__init__(msg); self.status, self.code, self.msg = status, code, msg

def clean(v, maxlen, field="message", required=True):
    if v is None: v = ""
    if not isinstance(v, str): raise ApiError(400, "invalid_type", "'%s' must be text." % field)
    v = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", v).strip()
    if required and not v: raise ApiError(400, "empty_message", "Please type a message before sending.")
    if len(v) > maxlen: raise ApiError(400, "too_long", "'%s' is too long (maximum %d characters)." % (field, maxlen))
    return v

def log(sid, msg, out):
    try:
        dept = (out.get("department") or {}).get("code")
        with closing(db()) as c:
            c.execute("INSERT INTO chats(ts,sid,message,intent,dept,urgency,ms) VALUES(?,?,?,?,?,?,?)",
                      (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), sid, msg[:200], out["intent"], dept, out["urgency"], out.get("ms", 0)))
            c.commit()
    except sqlite3.Error as e:
        sys.stderr.write("log error: %s\n" % e)

def api_chat(data, sid):
    msg = clean(data.get("message"), 500)
    t0 = time.perf_counter(); out = understand(msg, sid)
    out["ms"] = max(1, int((time.perf_counter() - t0) * 1000)); log(sid, msg, out); return out

def api_symptoms(data, sid):
    syms = data.get("symptoms", [])
    if not isinstance(syms, list) or len(syms) > 12: raise ApiError(400, "invalid_symptoms", "'symptoms' must be a list of up to 12 items.")
    syms = [clean(s, 60, "symptom") for s in syms]
    text = clean(data.get("text", ""), 300, "text", required=False)
    dur, age = data.get("duration", "today"), data.get("age", "adult")
    if dur not in ("today", "days", "week", "weeks"): raise ApiError(400, "invalid_duration", "Duration must be today, days, week or weeks.")
    if age not in ("child", "adult", "senior"): raise ApiError(400, "invalid_age", "Patient must be child, adult or senior.")
    if not syms and not text: raise ApiError(400, "no_symptoms", "Select or describe at least one symptom.")
    ctx = SESS.setdefault(sid, {"last": None, "name": None})
    out = symptoms_response(norm(" , ".join(syms) + " , " + text), ctx, dur, age)
    out["intent"] = "symptom_checker"; out["ms"] = 1; log(sid, ", ".join(syms + [text])[:200], out); return out

def api_departments():
    return {"hospital": HOSPITAL, "departments": [dview(d) for d in KB["depts"].values()]}

def api_dashboard():
    now = datetime.now(); day = now.strftime("%Y-%m-%d")
    with closing(db()) as c:
        q = lambda s, *a: c.execute(s, a).fetchall()
        one = lambda s, *a: c.execute(s, a).fetchone()[0]
        names = {k: short(v) for k, v in KB["depts"].items()}
        on = [x for x in KB["docs"] if today() in x["days"].split(",")]
        return {"total": one("SELECT COUNT(*) FROM chats"), "today": one("SELECT COUNT(*) FROM chats WHERE ts LIKE ?", day + "%"),
                "visitors": one("SELECT COUNT(DISTINCT sid) FROM chats"), "emergencies": one("SELECT COUNT(*) FROM chats WHERE urgency='emergency'"),
                "avg_ms": round(one("SELECT COALESCE(AVG(ms),0) FROM chats"), 1),
                "intents": [[r[0], r[1]] for r in q("SELECT intent, COUNT(*) n FROM chats GROUP BY intent ORDER BY n DESC")],
                "top_depts": [[names.get(r[0], r[0]), r[1]] for r in q("SELECT dept, COUNT(*) n FROM chats WHERE dept IS NOT NULL GROUP BY dept ORDER BY n DESC LIMIT 6")],
                "recent": [[r[0][11:16], r[1], r[2], names.get(r[3], "-"), r[4]] for r in q("SELECT ts,message,intent,dept,urgency FROM chats ORDER BY id DESC LIMIT 8")],
                "doctors_on_duty": [{"name": x["name"], "specialty": x["specialty"], "department": names[x["code"]], "room": x["room"]} for x in on],
                "waits": [{"name": short(KB["depts"][d["code"]] ), "wait": d["wait"], "open_now": d["open_now"]} for d in map(dview, KB["depts"].values()) if d["code"] != "EMR"],
                "updated": now.strftime("%H:%M:%S")}

class Handler(BaseHTTPRequestHandler):
    server_version = "MitraAI/1.0"
    def log_message(self, f, *a): sys.stderr.write("[%s] %s\n" % (datetime.now().strftime("%H:%M:%S"), f % a))
    def _send(self, code, obj=None, html=None):
        body = (html if html is not None else json.dumps(obj)).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8" if html is not None else "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body))); self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff"); self.end_headers(); self.wfile.write(body)
    def _err(self, status, code, msg): self._send(status, {"error": {"code": code, "message": msg}})
    def _limited(self):
        now, ip = time.time(), self.client_address[0]
        with LOCK:
            q = [x for x in HITS.get(ip, []) if now - x < 60]; q.append(now); HITS[ip] = q
            return len(q) > 90
    def _run(self, fn):
        try: fn()
        except ApiError as e: self._err(e.status, e.code, e.msg)
        except (BrokenPipeError, ConnectionResetError): pass
        except Exception:
            traceback.print_exc(); self._err(500, "server_error", "Something went wrong on my side. Please try again in a moment.")
    def do_GET(self): self._run(self._get)
    def do_POST(self): self._run(self._post)
    def _get(self):
        p = self.path.split("?")[0]
        if p in ("/", "/index.html"): return self._send(200, html=PAGE.replace("__H__", HOSPITAL))
        if p == "/api/health": return self._send(200, {"status": "ok", "time": datetime.now().isoformat(timespec="seconds")})
        if p == "/api/departments": return self._send(200, api_departments())
        if p == "/api/dashboard": return self._send(200, api_dashboard())
        raise ApiError(404, "not_found", "That page does not exist.")
    def _post(self):
        p = self.path.split("?")[0]
        if p not in ("/api/chat", "/api/symptoms"): raise ApiError(404, "not_found", "Unknown endpoint.")
        if self._limited(): raise ApiError(429, "rate_limited", "You are sending messages very quickly. Please wait a moment.")
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0: raise ApiError(400, "empty_body", "Request body is required.")
        if n > 8192: raise ApiError(413, "too_large", "Request is too large.")
        try: data = json.loads(self.rfile.read(n).decode("utf-8"))
        except (ValueError, UnicodeDecodeError): raise ApiError(400, "bad_json", "Request body must be valid JSON.")
        if not isinstance(data, dict): raise ApiError(400, "bad_json", "Request body must be a JSON object.")
        sid = data.get("session", "")
        if not isinstance(sid, str) or not SID_RE.match(sid): raise ApiError(400, "bad_session", "A valid session id is required.")
        self._send(200, api_chat(data, sid) if p == "/api/chat" else api_symptoms(data, sid))

# ----------------------------------------------------------------------------
# 5. USER INTERFACE
# ----------------------------------------------------------------------------
PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Mitra AI - __H__</title>
<style>
*{box-sizing:border-box;margin:0}
:root{--bg:#06141c;--p:rgba(13,36,48,.78);--b:rgba(125,211,200,.16);--t:#e8f3f1;--m:#8fb0ab;--c:#5eead4;--a:#fbbf24;--r:#fb7185;--g:#4ade80}
body{font:15px/1.55 "Avenir Next","Segoe UI",system-ui,sans-serif;color:var(--t);min-height:100vh;color-scheme:dark;
 background:radial-gradient(800px 480px at 8% -8%,#0b4a52 0,transparent 62%),radial-gradient(700px 460px at 100% 0,#3a2a0a 0,transparent 55%),var(--bg)}
button,input,select,textarea{font:inherit;color:inherit}
button{cursor:pointer}:focus-visible{outline:2px solid var(--c);outline-offset:2px}
.top{display:flex;align-items:center;gap:20px;padding:12px 24px;border-bottom:1px solid var(--b);position:sticky;top:0;z-index:5;background:rgba(6,20,28,.85);backdrop-filter:blur(12px);flex-wrap:wrap}
.logo{display:flex;align-items:baseline;gap:10px}.logo b{font-size:22px;letter-spacing:.3px;color:var(--c)}.logo small{color:var(--m)}
.tabs{display:flex;gap:6px;flex:1}.tabs button{background:none;border:1px solid transparent;border-radius:999px;padding:7px 16px;color:var(--m)}
.tabs button.on{background:rgba(94,234,212,.12);border-color:var(--b);color:var(--t)}
.ghost{background:none;border:1px solid var(--b);border-radius:999px;padding:6px 14px;color:var(--m)}.ghost.on{color:var(--c);border-color:var(--c)}
#clock{color:var(--m);margin-left:10px;font-variant-numeric:tabular-nums}
main{padding:20px 24px;max-width:1280px;margin:auto}.view{display:none}.view.on{display:block}.grid2.on{display:grid;grid-template-columns:minmax(320px,.85fr) 1.15fr;gap:18px}
.col{display:flex;flex-direction:column;gap:18px}
.panel{background:var(--p);border:1px solid var(--b);border-radius:22px;padding:18px}
h2{font-size:20px;margin-bottom:4px}.muted,.cap{color:var(--m);font-size:14px}.cap{margin-top:8px}
.rob{display:flex;flex-direction:column;align-items:center;padding:22px 18px 16px}
#robot{width:210px;filter:drop-shadow(0 0 28px rgba(94,234,212,.35));animation:float 5s ease-in-out infinite}
@keyframes float{50%{transform:translateY(-7px)}}
#eyes{transition:transform .15s}.eye{fill:var(--c);transform-box:fill-box;transform-origin:center;animation:blink 5s infinite}
@keyframes blink{0%,94%,100%{transform:scaleY(1)}97%{transform:scaleY(.08)}}
#mouth{fill:var(--c);transform-box:fill-box;transform-origin:center}
#robot.talk #mouth{animation:talk .26s infinite alternate}@keyframes talk{from{transform:scaleY(.7)}to{transform:scaleY(3.4)}}
#robot.thinking #eyes{animation:scan 1.1s infinite}@keyframes scan{0%,100%{transform:translateX(-8px)}50%{transform:translateX(8px)}}
#robot.alert .eye,#robot.alert #mouth,#robot.alert #ant{fill:var(--r)}#ant{fill:var(--a);animation:glow 2s infinite}@keyframes glow{50%{opacity:.35}}
.status{display:flex;align-items:center;gap:8px;color:var(--m);font-size:14px;margin-top:8px}.status i{width:9px;height:9px;border-radius:50%;background:var(--g);box-shadow:0 0 10px var(--g)}
.ph{display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;gap:8px;flex-wrap:wrap}
#floors{display:flex;gap:4px}#floors button{background:none;border:1px solid var(--b);border-radius:8px;padding:3px 11px;color:var(--m)}#floors button.on{background:var(--c);color:#04201c;border-color:var(--c)}
#map{width:100%;height:auto;border-radius:14px;background:#08202b}.corr{fill:#0d2f3d}.room{fill:#12394a;stroke:#2c6b78}.room.act{fill:#7a5a0e;stroke:var(--a);stroke-width:2}
#map text{fill:var(--t);font-size:10.5px;text-anchor:middle}#map .sub{fill:var(--m);font-size:9px}.route{fill:none;stroke:var(--a);stroke-width:3;stroke-dasharray:7 6;animation:dash .8s linear infinite}@keyframes dash{to{stroke-dashoffset:-13}}
.chat{display:flex;flex-direction:column;height:calc(100vh - 118px);min-height:560px}
#msgs{flex:1;overflow:auto;display:flex;flex-direction:column;gap:12px;padding-right:4px}
.msg{max-width:92%;display:flex;flex-direction:column;gap:8px}.msg.user{align-self:flex-end}.bub{padding:10px 14px;border-radius:16px;background:#12303d;border:1px solid var(--b)}
.msg.user .bub{background:linear-gradient(135deg,#0f766e,#115e59);border-color:transparent}.msg.err .bub{border-color:var(--r);color:#fecdd3}
.urg{padding:9px 13px;border-radius:12px;font-weight:600}.urg.emergency{background:rgba(251,113,133,.16);color:#fecdd3;border:1px solid var(--r)}.urg.soon{background:rgba(251,191,36,.14);color:#fde68a;border:1px solid var(--a)}.urg.routine{background:rgba(74,222,128,.12);color:#bbf7d0;border:1px solid var(--g)}
.dcard{border:1px solid var(--b);border-radius:14px;padding:12px;background:rgba(6,20,28,.5)}.dname{font-weight:700;margin-bottom:6px}
.meta{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px}.tag{font-size:12.5px;padding:2px 10px;border-radius:999px;background:rgba(94,234,212,.1);border:1px solid var(--b)}.tag.ok{color:#bbf7d0}.tag.bad{color:#fecdd3}
.act{background:var(--a);color:#2b1c00;border:0;border-radius:10px;padding:7px 14px;font-weight:700}
.rec{display:grid;grid-template-columns:1fr 48px;gap:2px 10px;margin:8px 0;align-items:center}.bar{grid-column:1/3;height:7px;border-radius:9px;background:#0b2631;overflow:hidden}.bar i{display:block;height:100%;background:linear-gradient(90deg,var(--c),var(--a))}
#chips{display:flex;gap:8px;flex-wrap:wrap;padding:10px 0}#chips button{background:rgba(94,234,212,.08);border:1px solid var(--b);border-radius:999px;padding:5px 13px;color:var(--c);font-size:14px}
.bar2{display:flex;gap:8px}.bar2 input{flex:1;background:#0a2230;border:1px solid var(--b);border-radius:14px;padding:11px 14px}
.send{background:var(--c);color:#04201c;border:0;border-radius:14px;padding:0 20px;font-weight:700}.ico{background:#0a2230;border:1px solid var(--b);border-radius:14px;padding:0 14px;color:var(--c)}.ico.on{background:var(--r);color:#fff}
.dots span{display:inline-block;width:7px;height:7px;margin:0 2px;border-radius:50%;background:var(--c);animation:bl 1s infinite}.dots span:nth-child(2){animation-delay:.15s}.dots span:nth-child(3){animation-delay:.3s}@keyframes bl{50%{opacity:.2}}
.dgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:14px;margin-top:14px}.dgrid .panel{cursor:pointer;transition:border-color .2s}.dgrid .panel:hover{border-color:var(--c)}
.search{width:100%;max-width:420px;background:#0a2230;border:1px solid var(--b);border-radius:14px;padding:10px 14px}
#symchips{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0}#symchips button{background:none;border:1px solid var(--b);border-radius:999px;padding:5px 13px;color:var(--m)}#symchips button.on{background:rgba(94,234,212,.15);border-color:var(--c);color:var(--t)}
textarea,select{width:100%;background:#0a2230;border:1px solid var(--b);border-radius:12px;padding:10px 12px;margin:6px 0 12px}textarea{min-height:84px;resize:vertical}.row{display:grid;grid-template-columns:1fr 1fr;gap:12px}.wide{width:100%;padding:12px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:14px;margin-bottom:18px}.kpi b{display:block;font-size:30px;color:var(--c)}.kpi span{color:var(--m)}
.d2{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:18px}.d2 h3{margin-bottom:10px;font-size:16px}
.bl{display:grid;grid-template-columns:150px 1fr 40px;gap:10px;align-items:center;margin:7px 0;font-size:14px}.bl .bar{grid-column:auto}
table{width:100%;border-collapse:collapse;font-size:14px}td{padding:6px 8px;border-top:1px solid var(--b);vertical-align:top}
#toast{position:fixed;bottom:22px;left:50%;transform:translateX(-50%);background:#3b1220;border:1px solid var(--r);color:#fecdd3;padding:10px 18px;border-radius:12px;display:none;z-index:9}
@media(max-width:960px){.grid2.on{grid-template-columns:1fr}.chat{height:auto;min-height:520px}#msgs{max-height:55vh}}
@media(prefers-reduced-motion:reduce){*{animation:none!important}}
</style></head><body>
<header class="top"><div class="logo"><b>Mitra AI</b><small>__H__</small></div>
<nav class="tabs"><button class="on" data-v="assist">Assistant</button><button data-v="depts">Departments</button><button data-v="sym">Symptom Checker</button><button data-v="dash">Dashboard</button></nav>
<div><button id="vt" class="ghost">Voice: off</button><span id="clock"></span></div></header>
<main>
<section id="v-assist" class="view on grid2">
 <div class="col">
  <div class="panel rob"><svg id="robot" viewBox="0 0 200 200" aria-label="Mitra robot">
   <line x1="100" y1="24" x2="100" y2="42" stroke="#2c6b78" stroke-width="4"/><circle id="ant" cx="100" cy="18" r="7"/>
   <rect x="22" y="86" width="14" height="40" rx="7" fill="#12394a"/><rect x="164" y="86" width="14" height="40" rx="7" fill="#12394a"/>
   <rect x="32" y="40" width="136" height="124" rx="46" fill="#14414f" stroke="#2c6b78" stroke-width="3"/>
   <rect x="46" y="60" width="108" height="76" rx="30" fill="#031016"/>
   <g id="eyes"><ellipse class="eye" cx="78" cy="92" rx="11" ry="14"/><ellipse class="eye" cx="122" cy="92" rx="11" ry="14"/></g>
   <ellipse id="mouth" cx="100" cy="122" rx="13" ry="3"/>
   <rect x="84" y="148" width="32" height="6" rx="3" fill="#2c6b78"/></svg>
   <div class="status"><i></i><span id="stat">Online and ready to help</span></div></div>
  <div class="panel"><div class="ph"><b>Hospital map</b><div id="floors"></div></div><svg id="map" viewBox="0 0 500 250"></svg><p class="cap" id="mapcap">Ask me where something is and I will draw the route.</p></div>
 </div>
 <div class="panel chat"><div id="msgs" aria-live="polite"></div><div id="chips"></div>
  <div class="bar2"><button class="ico" id="mic" title="Speak your question">Mic</button><input id="inp" maxlength="500" autocomplete="off" placeholder="Ask me anything, for example: Where is the X-ray room?"><button class="send" id="go">Send</button></div></div>
</section>
<section id="v-depts" class="view"><h2>Departments</h2><p class="muted">Select a department to get directions from Reception.</p><input class="search" id="dq" placeholder="Search by name or floor"><div class="dgrid" id="dgrid"></div></section>
<section id="v-sym" class="view grid2">
 <div class="panel"><h2>Symptom checker</h2><p class="muted">Select what applies and add details. I will suggest where to go.</p><div id="symchips"></div>
  <label>Anything else you want to tell me?<textarea id="symtxt" maxlength="300" placeholder="For example: pain started two days ago after a fall"></textarea></label>
  <div class="row"><label>How long?<select id="dur"><option value="today">Since today</option><option value="days">A few days</option><option value="week">About a week</option><option value="weeks">More than a week</option></select></label>
  <label>Patient<select id="age"><option value="adult">Adult</option><option value="child">Child</option><option value="senior">Senior (65+)</option></select></label></div>
  <button class="send wide" id="symgo">Find my department</button></div>
 <div class="panel" id="symres"><h2>Your recommendation</h2><p class="muted">Results appear here. This tool guides you to a department and does not diagnose.</p></div>
</section>
<section id="v-dash" class="view"><h2>Reception dashboard</h2><p class="muted" id="upd" style="margin-bottom:14px"></p><div class="kpis" id="kpis"></div>
 <div class="d2"><div class="panel"><h3>What visitors ask about</h3><div id="d-int"></div></div><div class="panel"><h3>Most requested departments</h3><div id="d-dep"></div></div>
 <div class="panel"><h3>Live waiting times (minutes)</h3><div id="d-wait"></div></div><div class="panel"><h3>Doctors on duty today</h3><div id="d-doc"></div></div>
 <div class="panel" style="grid-column:1/-1"><h3>Recent conversations (staff view)</h3><table id="d-rec"></table></div></div></section>
</main><div id="toast" role="alert"></div>
<script>
const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)];
const h=(t,a={},...k)=>{const e=document.createElement(t);for(const[x,v]of Object.entries(a)){if(x==='class')e.className=v;else if(x.startsWith('on'))e.addEventListener(x.slice(2),v);else e.setAttribute(x,v)}k.flat().forEach(c=>e.append(c instanceof Node?c:document.createTextNode(c??'')));return e};
const sid=(()=>{let s=sessionStorage.getItem('sid');if(!s){s='s'+Math.random().toString(36).slice(2,12)+Date.now().toString(36);sessionStorage.setItem('sid',s)}return s})();
let DEPTS=[],curFloor=0,route=null,voice=false;const robot=$('#robot');
async function api(p,body){try{const r=await fetch(p,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{});
 const j=await r.json().catch(()=>({}));if(!r.ok)throw new Error(j.error?.message||'Request failed ('+r.status+')');return j}
 catch(e){if(e instanceof TypeError)throw new Error('I cannot reach the Mitra server. Check that it is still running, then try again.');throw e}}
function toast(m){const t=$('#toast');t.textContent=m;t.style.display='block';clearTimeout(toast.x);toast.x=setTimeout(()=>t.style.display='none',3800)}
const STAT={happy:'Online and ready to help',thinking:'Thinking...',alert:'Priority alert',neutral:'Listening'};
function emote(e){robot.classList.remove('thinking','alert');if(e==='thinking'||e==='alert')robot.classList.add(e);$('#stat').textContent=STAT[e]||STAT.happy}
addEventListener('mousemove',e=>{const r=robot.getBoundingClientRect();const dx=Math.max(-6,Math.min(6,(e.clientX-r.x-r.width/2)/60)),dy=Math.max(-4,Math.min(4,(e.clientY-r.y-r.height/2)/80));$('#eyes').style.transform=`translate(${dx}px,${dy}px)`});
setInterval(()=>$('#clock').textContent=new Date().toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'}),1000);
$$('.tabs button').forEach(b=>b.onclick=()=>show(b.dataset.v));
function show(v){$$('.tabs button').forEach(b=>b.classList.toggle('on',b.dataset.v===v));$$('.view').forEach(s=>s.classList.toggle('on',s.id==='v-'+v));if(v==='dash')loadDash()}
/* ---- map ---- */
const NS='http://www.w3.org/2000/svg';
function wrap(s,n){const o=[];let l='';s.split(' ').forEach(w=>{if((l+' '+w).trim().length>n){o.push(l);l=w}else l=(l+' '+w).trim()});o.push(l);return o}
function drawMap(){const svg=$('#map');svg.innerHTML='';const el=(t,a,x)=>{const e=document.createElementNS(NS,t);for(const k in a)e.setAttribute(k,a[k]);if(x)e.textContent=x;svg.append(e);return e};
 el('rect',{x:0,y:118,width:500,height:54,class:'corr'});el('text',{x:200,y:149,class:'sub'},'main corridor');
 DEPTS.filter(d=>d.floor===curFloor).forEach(d=>{const x=10+110*d.slot,act=route&&route.code===d.code;el('rect',{x,y:10,width:100,height:100,rx:10,class:'room'+(act?' act':'')});
  wrap(d.name.split(' (')[0],13).forEach((l,i)=>el('text',{x:x+50,y:46+i*13},l));el('text',{x:x+50,y:100,class:'sub'},'Room '+d.room.split(' ')[0])});
 el('rect',{x:455,y:178,width:38,height:56,rx:8,class:'room'});el('text',{x:474,y:210,class:'sub'},'Elevator');
 if(curFloor===0){el('circle',{cx:250,cy:214,r:9,fill:'#5eead4'});el('text',{x:250,y:240,class:'sub'},'You are here - Reception')}
 if(route&&route.floor===curFloor){const dx=10+110*route.slot+50,s=curFloor===0?[250,203]:[474,178];
  const pts=curFloor===0?[s,[250,146],[dx,146],[dx,112]]:[s,[474,146],[dx,146],[dx,112]];const d='M'+pts.map(p=>p.join(' ')).join(' L');
  el('path',{d,class:'route'});const c=el('circle',{r:5,fill:'#fbbf24'});const a=document.createElementNS(NS,'animateMotion');a.setAttribute('dur','3s');a.setAttribute('repeatCount','indefinite');a.setAttribute('path',d);c.append(a)}
 $$('#floors button').forEach((b,i)=>b.classList.toggle('on',i===curFloor))}
function buildFloors(){const f=$('#floors');['G','1','2','3'].forEach((n,i)=>f.append(h('button',{onclick:()=>{curFloor=i;drawMap()},title:['Ground','1st','2nd','3rd'][i]+' floor'},n)))}
function showRoute(d){route=d;curFloor=d.floor;drawMap();$('#mapcap').textContent=d.name.split(' (')[0]+': '+d.directions}
/* ---- chat ---- */
const msgs=$('#msgs'),scroll=()=>msgs.scrollTop=msgs.scrollHeight;
function addMsg(who,text,cls=''){const b=h('div',{class:'bub'},text);const m=h('div',{class:'msg '+who+' '+cls},b);msgs.append(m);scroll();return m}
function tag(t,c=''){return h('span',{class:'tag '+c},t)}
function deptCard(d){return h('div',{class:'dcard'},h('div',{class:'dname'},d.name),h('div',{class:'meta'},tag(d.floor_label),tag('Room '+d.room),tag(d.open_now?'Open now':'Closed',d.open_now?'ok':'bad'),tag(d.wait?'About '+d.wait+' min wait':'No wait')),h('button',{class:'act',onclick:()=>{show('assist');showRoute(d)}},'Show route on map'))}
function typeText(el,txt){return new Promise(res=>{robot.classList.add('talk');let i=0;const st=Math.max(1,Math.ceil(txt.length/90));const iv=setInterval(()=>{i+=st;el.textContent=txt.slice(0,i);scroll();if(i>=txt.length){clearInterval(iv);if(!voice)robot.classList.remove('talk');res()}},16)})}
function speak(t){if(!voice||!window.speechSynthesis)return;speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(t);u.lang='en-US';u.onstart=()=>robot.classList.add('talk');u.onend=()=>robot.classList.remove('talk');speechSynthesis.speak(u)}
function recs(r){return r.recommendations.length>1||r.intent==='symptom_checker'?r.recommendations.map(x=>h('div',{},h('div',{class:'rec'},h('span',{},x.department.name+' - '+x.department.floor_label),h('b',{},x.confidence+'%'),h('div',{class:'bar'},h('i',{style:'width:'+x.confidence+'%'}))),h('button',{class:'act',onclick:()=>{show('assist');showRoute(x.department)}},'Show route'))):[]}
const URG={emergency:'Emergency: please go to Emergency now',soon:'Please be seen today',routine:'Routine: a normal consultation is suitable'};
async function botSay(r){emote(r.emotion);const m=addMsg('bot','');speak(r.reply);await typeText(m.firstChild,r.reply);
 if(r.intent==='symptoms'||r.urgency==='emergency')m.append(h('div',{class:'urg '+r.urgency},URG[r.urgency]));
 if(r.intent==='symptoms')m.append(...recs(r));else if(r.department)m.append(deptCard(r.department));
 const d=r.department||(r.recommendations[0]&&r.recommendations[0].department);if(d)showRoute(d);
 setChips(r.chips&&r.chips.length?r.chips:[]);scroll()}
function setChips(c){const e=$('#chips');e.innerHTML='';c.forEach(t=>e.append(h('button',{onclick:()=>send(t)},t)))}
function typing(on){let t=$('#typ');if(on&&!t){const m=h('div',{class:'msg bot',id:'typ'},h('div',{class:'bub dots'},h('span'),h('span'),h('span')));msgs.append(m);scroll()}else if(!on&&t)t.remove()}
async function send(text){text=(text||'').trim();if(!text){toast('Please type a message first.');return}if(text.length>500){toast('Please keep your message under 500 characters.');return}
 addMsg('user',text);$('#inp').value='';setChips([]);emote('thinking');typing(true);
 try{const r=await api('/api/chat',{message:text,session:sid});typing(false);await botSay(r)}
 catch(e){typing(false);emote('alert');addMsg('bot',e.message,'err');setTimeout(()=>emote('happy'),2500)}}
$('#go').onclick=()=>send($('#inp').value);$('#inp').addEventListener('keydown',e=>{if(e.key==='Enter')send($('#inp').value)});
$('#vt').onclick=e=>{voice=!voice;e.target.classList.toggle('on',voice);e.target.textContent='Voice: '+(voice?'on':'off');if(!voice&&window.speechSynthesis)speechSynthesis.cancel()};
const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
if(SR){$('#mic').onclick=()=>{const r=new SR();r.lang='en-US';r.onresult=e=>send(e.results[0][0].transcript);r.onerror=e=>toast('Microphone problem: '+e.error);r.onstart=()=>$('#mic').classList.add('on');r.onend=()=>$('#mic').classList.remove('on');r.start()}}else $('#mic').style.display='none';
/* ---- departments ---- */
function renderDepts(){const q=$('#dq').value.toLowerCase(),g=$('#dgrid');g.innerHTML='';
 DEPTS.filter(d=>(d.name+' '+d.floor_label+' '+d.room).toLowerCase().includes(q)).forEach(d=>{const c=h('div',{class:'panel',tabindex:'0',onclick:()=>{show('assist');send('Where is the '+d.name.split(' (')[0]+'?')}},h('div',{class:'dname'},d.name),h('p',{class:'muted'},d.description),h('div',{class:'meta',style:'margin-top:10px'},tag(d.floor_label),tag('Room '+d.room),tag(d.hours),tag(d.open_now?'Open now':'Closed',d.open_now?'ok':'bad')));
  c.addEventListener('keydown',e=>{if(e.key==='Enter')c.click()});g.append(c)});
 if(!g.children.length)g.append(h('p',{class:'muted'},'No department matches that search. Try a floor or a room number.'))}
$('#dq').oninput=renderDepts;
/* ---- symptom checker ---- */
['Fever','Cough','Headache','Chest pain','Stomach ache','Vomiting','Skin rash','Toothache','Eye pain','Ear pain','Back pain','Joint pain','Sore throat','Dizziness','Difficulty breathing','Blurred vision'].forEach(s=>$('#symchips').append(h('button',{onclick:e=>e.target.classList.toggle('on')},s)));
$('#symgo').onclick=async()=>{const syms=$$('#symchips .on').map(b=>b.textContent),text=$('#symtxt').value.trim();
 if(!syms.length&&!text){toast('Select at least one symptom or describe how you feel.');return}
 const box=$('#symres');box.innerHTML='';box.append(h('p',{class:'muted'},'Analyzing...'));
 try{const r=await api('/api/symptoms',{session:sid,symptoms:syms,text,duration:$('#dur').value,age:$('#age').value});box.innerHTML='';
  box.append(h('h2',{},'Your recommendation'),h('div',{class:'urg '+r.urgency,style:'margin:10px 0'},URG[r.urgency]),h('p',{style:'margin-bottom:12px'},r.reply),...recs(r));emote(r.emotion);speak(r.reply)}
 catch(e){box.innerHTML='';box.append(h('p',{class:'bub err'},e.message))}};
/* ---- dashboard ---- */
const bars=(rows)=>{const mx=Math.max(1,...rows.map(r=>r[1]));return rows.map(r=>h('div',{class:'bl'},h('span',{},r[0]),h('div',{class:'bar'},h('i',{style:'width:'+(100*r[1]/mx)+'%'})),h('b',{},r[1])))};
async function loadDash(){try{const d=await api('/api/dashboard');$('#upd').textContent='Updated '+d.updated+'. Refreshes automatically.';
 $('#kpis').replaceChildren(...[['Conversations',d.total],['Today',d.today],['Visitors',d.visitors],['Emergency alerts',d.emergencies],['Avg response',d.avg_ms+' ms']].map(k=>h('div',{class:'panel kpi'},h('b',{},k[1]),h('span',{},k[0]))));
 $('#d-int').replaceChildren(...bars(d.intents));$('#d-dep').replaceChildren(...bars(d.top_depts));
 $('#d-wait').replaceChildren(...bars(d.waits.map(w=>[w.name+(w.open_now?'':' (closed)'),w.wait])));
 $('#d-doc').replaceChildren(...d.doctors_on_duty.map(x=>h('div',{style:'margin:5px 0'},h('b',{},x.name),' ',h('span',{class:'muted'},x.specialty+', room '+x.room))));
 $('#d-rec').replaceChildren(...d.recent.map(r=>h('tr',{},h('td',{class:'muted'},r[0]),h('td',{},r[1]),h('td',{},tag(r[2])),h('td',{class:'muted'},r[3]))))}
 catch(e){toast(e.message)}}
setInterval(()=>{if($('#v-dash').classList.contains('on'))loadDash()},10000);
/* ---- start ---- */
(async()=>{buildFloors();drawMap();
 try{DEPTS=(await api('/api/departments')).departments;drawMap();renderDepts()}catch(e){toast(e.message)}
 const m=addMsg('bot','');await typeText(m.firstChild,'Hello, I am Mitra, your virtual reception assistant. I can show you the way, suggest a department for your symptoms, and answer questions about the hospital. How can I help?');
 setChips(['Where is the X-ray room?','I have a fever and headache','Pharmacy opening hours','Where is the laboratory?','Which doctors are on duty today?','What are the visiting hours?'])})();
</script></body></html>"""

# ----------------------------------------------------------------------------
# 6. ENTRY POINT
# ----------------------------------------------------------------------------
def selftest():
    sid, tests = "selftest01", ["hello", "Where is the X-ray room?", "when does it open", "I have a fever and a headache", "my son has a toothache",
        "I have severe chest pain", "Where is Dr Kamau", "whare is the pharmcy", "what are the visiting hours", "blah blah", "my name is Wanjiru"]
    for q in tests:
        o = understand(q, sid)
        print("%-34s -> %-12s %-5s %s" % (q, o["intent"], (o["department"] or {}).get("code", "-"), o["urgency"]))

def main():
    a = sys.argv[1:]
    port = int(a[a.index("--port") + 1]) if "--port" in a else int(os.environ.get("PORT", 8000))
    init_db(); load_kb()
    if "--selftest" in a: return selftest()
        srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    url = "http://127.0.0.1:%d" % port
    print("\n  Mitra AI is running at %s   (press Ctrl+C to stop)\n" % url)
    if "--no-browser" not in a and not os.environ.get("RENDER"):
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try: srv.serve_forever()
    except KeyboardInterrupt: print("\n  Mitra AI stopped. Goodbye!")
    finally: srv.server_close()

if __name__ == "__main__":
    main()
