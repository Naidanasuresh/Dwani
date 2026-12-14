"""110-sentence evaluation corpus for Dwani Tenglish Intelligence Engine (Phase 2.2.1).

All Tenglish -> Telugu expected outputs are engineering reference targets marked
`needs_native_speaker_review=True` and must not be represented as native-validated.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EvalCase:
    id: str
    category: str
    input_text: str
    expected_telugu_script: str
    expected_detect_tenglish: bool
    preserved_english_tokens: tuple[str, ...]
    expected_suffix_splits: tuple[str, ...] = ()
    needs_native_speaker_review: bool = True


CORPUS: list[EvalCase] = [
    # 1. Everyday conversational Tenglish (20)
    EvalCase("CONV-01", "conversational", "Nenu repu office ki velthanu", "నేను రేపు ఆఫీసుకు వెళ్తాను", True, ()),
    EvalCase("CONV-02", "conversational", "Meeting ayyaka call cheyyi", "మీటింగ్ అయ్యాక call చేయి", True, ("call",)),
    EvalCase("CONV-03", "conversational", "Nenu project complete chesanu", "నేను project complete చేశాను", True, ("project", "complete")),
    EvalCase("CONV-04", "conversational", "Nenu repu morning intiki vasthanu.", "నేను రేపు morning ఇంటికి వస్తాను.", True, ("morning",)),
    EvalCase("CONV-05", "conversational", "Nuvvu lunch chesava leda?", "నువ్వు lunch చేశావా లేదా?", True, ("lunch",)),
    EvalCase("CONV-06", "conversational", "Manam evening 6 ki coffee ki podama?", "మనం evening 6 కి coffee కి పోదామా?", True, ("evening", "coffee")),
    EvalCase("CONV-07", "conversational", "Naaku konchem time kavali.", "నాకు కొంచెం time కావాలి.", True, ("time",)),
    EvalCase("CONV-08", "conversational", "Ee weekend movie ki veldam.", "ఈ weekend movie కి వెళ్దాం.", True, ("weekend", "movie")),
    EvalCase("CONV-09", "conversational", "Amma nanna baagunnara?", "అమ్మ నాన్న బాగున్నారా?", True, ()),
    EvalCase("CONV-10", "conversational", "Ippudu nenu busy ga unnanu, tarvata call chesthanu.", "ఇప్పుడు నేను busy గా ఉన్నాను, తర్వాత call చేస్తాను.", True, ("busy", "call")),
    EvalCase("CONV-11", "conversational", "Ninna night late ga intiki vachanu.", "నిన్న night late గా ఇంటికి వచ్చాను.", True, ("night", "late")),
    EvalCase("CONV-12", "conversational", "Ee roju traffic chala ekkuva undi.", "ఈ రోజు traffic చాలా ఎక్కువ ఉంది.", True, ("traffic",)),
    EvalCase("CONV-13", "conversational", "Meeru dinner chesara?", "మీరు dinner చేశారా?", True, ("dinner",)),
    EvalCase("CONV-14", "conversational", "Naaku idi chala nachindi.", "నాకు ఇది చాలా నచ్చింది.", True, ()),
    EvalCase("CONV-15", "conversational", "Repu podunna 7 ki levali.", "రేపు పొద్దున్న 7 కి లేవాలి.", True, ()),
    EvalCase("CONV-16", "conversational", "Memu andaram kalisi lunch ki vellamu.", "మేము అందరం కలిసి lunch కి వెళ్ళాము.", True, ("lunch",)),
    EvalCase("CONV-17", "conversational", "Nuvvu ekkada unnavu ippudu?", "నువ్వు ఎక్కడ ఉన్నావు ఇప్పుడు?", True, ()),
    EvalCase("CONV-18", "conversational", "Konchem water ivvandi please.", "కొంచెం water ఇవ్వండి please.", True, ("water", "please")),
    EvalCase("CONV-19", "conversational", "Naaku nidra vasthundi.", "నాకు నిద్ర వస్తుంది.", True, ()),
    EvalCase("CONV-20", "conversational", "Sare, repu kaluddam.", "సరే, రేపు కలుద్దాం.", True, ()),

    # 2. Office & professional conversations (15)
    EvalCase("OFF-01", "office", "Manager tho 11 AM ki review meeting undi.", "manager తో 11 AM కి review మీటింగ్ ఉంది.", True, ("Manager", "AM", "review")),
    EvalCase("OFF-02", "office", "Repu client demo ki slides ready cheyandi.", "రేపు client demo కి slides ready చేయండి.", True, ("client", "demo", "slides", "ready")),
    EvalCase("OFF-03", "office", "Sprint planning tarvata task assign chesthanu.", "sprint planning తర్వాత task assign చేస్తాను.", True, ("Sprint", "planning", "task", "assign")),
    EvalCase("OFF-04", "office", "Email lo report pampinchanu, check cheyyi.", "email లో report పంపించాను, check చేయి.", True, ("Email", "report", "check")),
    EvalCase("OFF-05", "office", "Meeting ayyaka nenu meeku update isthanu.", "మీటింగ్ అయ్యాక నేను మీకు update ఇస్తాను.", True, ("update",)),
    EvalCase("OFF-06", "office", "Team tho daily standup 9:30 ki start avuthundi.", "team తో daily standup 9:30 కి start అవుతుంది.", True, ("Team", "daily", "standup", "start")),
    EvalCase("OFF-07", "office", "Deadline Friday varaku extend chesaru.", "deadline Friday వరకు extend చేశారు.", True, ("Deadline", "Friday", "extend")),
    EvalCase("OFF-08", "office", "Nenu leave apply chesanu repu kosam.", "నేను leave apply చేశాను రేపు కోసం.", True, ("leave", "apply")),
    EvalCase("OFF-09", "office", "Client feedback gurunchi discuss cheddam.", "client feedback గురించి discuss చేద్దాం.", True, ("Client", "feedback", "discuss")),
    EvalCase("OFF-10", "office", "Interview schedule tomorrow afternoon pettandi.", "interview schedule tomorrow afternoon పెట్టండి.", True, ("Interview", "schedule", "tomorrow", "afternoon")),
    EvalCase("OFF-11", "office", "Presentation chala baagundi ani manager chepparu.", "presentation చాలా బాగుంది అని manager చెప్పారు.", True, ("Presentation", "manager")),
    EvalCase("OFF-12", "office", "Document review chesi approval ivvandi.", "document review చేసి approval ఇవ్వండి.", True, ("Document", "review", "approval")),
    EvalCase("OFF-13", "office", "Budget sheet share cheyyi naatho.", "budget sheet share చేయి నాతో.", True, ("Budget", "sheet", "share")),
    EvalCase("OFF-14", "office", "Office nunchi 6 PM ki bayataki vasthanu.", "ఆఫీసు నుంచి 6 PM కి బయటకి వస్తాను.", True, ("PM",)),
    EvalCase("OFF-15", "office", "Quarter target achieve chesamu manam.", "quarter target achieve చేశాము మనం.", True, ("Quarter", "target", "achieve")),

    # 3. Technical vocabulary (15)
    EvalCase("TECH-01", "technical", "Dwani API Python lo build chesamu, GitHub lo commit cheyyi.", "Dwani API Python లో build చేశాము, GitHub లో commit చేయి.", True, ("Dwani", "API", "Python", "build", "GitHub", "commit")),
    EvalCase("TECH-02", "technical", "Docker container lo FastAPI server run avuthundi.", "Docker container లో FastAPI server run అవుతుంది.", True, ("Docker", "container", "FastAPI", "server", "run")),
    EvalCase("TECH-03", "technical", "Database migration tarvata unit tests run cheyali.", "database migration తర్వాత unit tests run చేయాలి.", True, ("Database", "migration", "unit", "tests", "run")),
    EvalCase("TECH-04", "technical", "React frontend lo state update avvatledu.", "React frontend లో state update అవ్వట్లేదు.", True, ("React", "frontend", "state", "update")),
    EvalCase("TECH-05", "technical", "Rust backend lo memory leak fix chesanu.", "Rust backend లో memory leak fix చేశాను.", True, ("Rust", "backend", "memory", "leak", "fix")),
    EvalCase("TECH-06", "technical", "Production deploy mundu staging lo test cheddam.", "production deploy ముందు staging లో test చేద్దాం.", True, ("Production", "deploy", "staging", "test")),
    EvalCase("TECH-07", "technical", "JWT token expire ayindi, refresh cheyandi.", "JWT token expire అయింది, refresh చేయండి.", True, ("JWT", "token", "expire", "refresh")),
    EvalCase("TECH-08", "technical", "ASR latency reduce cheyadaniki VAD add chesamu.", "ASR latency reduce చేయడానికి VAD add చేశాము.", True, ("ASR", "latency", "reduce", "VAD", "add")),
    EvalCase("TECH-09", "technical", "Pull request merge chesi release tag push cheyyi.", "pull request merge చేసి release tag push చేయి.", True, ("Pull", "request", "merge", "release", "tag", "push")),
    EvalCase("TECH-10", "technical", "CPU usage 80% ki vellindi, cache clear cheyyi.", "CPU usage 80% కి వెళ్ళింది, cache clear చేయి.", True, ("CPU", "usage", "cache", "clear")),
    EvalCase("TECH-11", "technical", "JSON payload validate cheyaledu endpoint.", "JSON payload validate చేయలేదు endpoint.", True, ("JSON", "payload", "validate", "endpoint")),
    EvalCase("TECH-12", "technical", "Local model load avvadaniki 2 seconds pattindi.", "local model load అవ్వడానికి 2 seconds పట్టింది.", True, ("Local", "model", "load", "seconds")),
    EvalCase("TECH-13", "technical", "SQLite query slow ga undi, index add cheyali.", "SQLite query slow గా ఉంది, index add చేయాలి.", True, ("SQLite", "query", "slow", "index", "add")),
    EvalCase("TECH-14", "technical", "WebSocket connection drop ayindi network error valla.", "WebSocket connection drop అయింది network error వల్ల.", True, ("WebSocket", "connection", "drop", "network", "error")),
    EvalCase("TECH-15", "technical", "Linux server lo logs check chesanu, error em ledu.", "Linux server లో logs check చేశాను, error ఏం లేదు.", True, ("Linux", "server", "logs", "check", "error")),

    # 4. English words with Telugu suffixes (15)
    EvalCase("SUF-01", "suffixes", "Nenu projectlo APIki update isthanu.", "నేను project లో API కి update ఇస్తాను.", True, ("project", "API", "update"), ("project లో", "API కి")),
    EvalCase("SUF-02", "suffixes", "Teamtho meetinglo discuss cheddam.", "team తో మీటింగ్ లో discuss చేద్దాం.", True, ("Team", "discuss"), ("Team తో",)),
    EvalCase("SUF-03", "suffixes", "Laptopni chargerki connect cheyyi.", "laptop ని charger కి connect చేయి.", True, ("Laptop", "charger", "connect"), ("Laptop ని", "charger కి")),
    EvalCase("SUF-04", "suffixes", "Servernunchi log file download chesanu.", "server నుంచి log file download చేశాను.", True, ("Server", "log", "file", "download"), ("Server నుంచి",)),
    EvalCase("SUF-05", "suffixes", "Branchlo commit chesi PR raise cheyyi.", "branch లో commit చేసి PR raise చేయి.", True, ("Branch", "commit", "PR", "raise"), ("Branch లో",)),
    EvalCase("SUF-06", "suffixes", "Officelo naaku chala pani undi.", "ఆఫీసులో నాకు చాలా పని ఉంది.", True, (), ("ఆఫీసులో",)),
    EvalCase("SUF-07", "suffixes", "Phoneki notification vachindi.", "phone కి notification వచ్చింది.", True, ("Phone", "notification"), ("Phone కి",)),
    EvalCase("SUF-08", "suffixes", "Userki permission grant cheyandi.", "user కి permission grant చేయండి.", True, ("User", "permission", "grant"), ("User కి",)),
    EvalCase("SUF-09", "suffixes", "Clienttho calllo matladanu.", "client తో call లో మాట్లాడాను.", True, ("Client", "call"), ("Client తో", "call లో")),
    EvalCase("SUF-10", "suffixes", "Databaselo new table create chesamu.", "database లో new table create చేశాము.", True, ("Database", "new", "table", "create"), ("Database లో",)),
    EvalCase("SUF-11", "suffixes", "Appki update release chesaru.", "app కి update release చేశారు.", True, ("App", "update", "release"), ("App కి",)),
    EvalCase("SUF-12", "suffixes", "Folderlo 5 files unnayi.", "folder లో 5 files ఉన్నాయి.", True, ("Folder", "files"), ("Folder లో",)),
    EvalCase("SUF-13", "suffixes", "Ticketni sprintlo add chesanu.", "ticket ని sprint లో add చేశాను.", True, ("Ticket", "sprint", "add"), ("Ticket ని", "sprint లో")),
    EvalCase("SUF-14", "suffixes", "Modelni CPUlo test chesamu.", "model ని CPU లో test చేశాము.", True, ("Model", "CPU", "test"), ("Model ని", "CPU లో")),
    EvalCase("SUF-15", "suffixes", "Backendnunchi response raledu.", "backend నుంచి response రాలేదు.", True, ("Backend", "response"), ("Backend నుంచి",)),

    # 5. Names, brands & product names (10)
    EvalCase("BRAND-01", "brands", "Suresh ki WhatsApp lo message pampinchu.", "Suresh కి WhatsApp లో message పంపించు.", True, ("Suresh", "WhatsApp", "message")),
    EvalCase("BRAND-02", "brands", "ChatGPT lo prompt test chesi Slack lo share cheyyi.", "ChatGPT లో prompt test చేసి Slack లో share చేయి.", True, ("ChatGPT", "prompt", "test", "Slack", "share")),
    EvalCase("BRAND-03", "brands", "Hyderabad nunchi Bengaluru ki flight book chesanu.", "Hyderabad నుంచి Bengaluru కి flight book చేశాను.", True, ("Hyderabad", "Bengaluru", "flight", "book")),
    EvalCase("BRAND-04", "brands", "Chrome lo Appwrite console open cheyyi.", "Chrome లో Appwrite console open చేయి.", True, ("Chrome", "Appwrite", "console", "open")),
    EvalCase("BRAND-05", "brands", "Microsoft Word lo document save chesanu.", "Microsoft Word లో document save చేశాను.", True, ("Microsoft", "Word", "document", "save")),
    EvalCase("BRAND-06", "brands", "Google Drive lo recording upload cheyandi.", "Google Drive లో recording upload చేయండి.", True, ("Google", "Drive", "recording", "upload")),
    EvalCase("BRAND-07", "brands", "Windows laptop lo Tauri app run avuthundi.", "Windows laptop లో Tauri app run అవుతుంది.", True, ("Windows", "laptop", "Tauri", "app", "run")),
    EvalCase("BRAND-08", "brands", "Sarvam API key backend lo secure ga pettamu.", "Sarvam API key backend లో secure గా పెట్టాము.", True, ("Sarvam", "API", "key", "backend", "secure")),
    EvalCase("BRAND-09", "brands", "Notion lo meeting notes update chesanu.", "Notion లో meeting notes update చేశాను.", True, ("Notion", "meeting", "notes", "update")),
    EvalCase("BRAND-10", "brands", "Vijayawada ki repu train lo velthunna.", "Vijayawada కి రేపు train లో వెళ్తున్నా.", True, ("Vijayawada", "train")),

    # 6. Numbers, dates & punctuation (10)
    EvalCase("NUM-01", "numbers", "Repu morning 10:30 ki Hyderabad lo demo undi.", "రేపు morning 10:30 కి Hyderabad లో demo ఉంది.", True, ("morning", "Hyderabad", "demo")),
    EvalCase("NUM-02", "numbers", "Dec 15, 2026 ki release schedule undi!", "Dec 15, 2026 కి release schedule ఉంది!", True, ("Dec", "release", "schedule")),
    EvalCase("NUM-03", "numbers", "Total 250 users ki 50% discount isthunnaru?", "total 250 users కి 50% discount ఇస్తున్నారు?", True, ("Total", "users", "discount")),
    EvalCase("NUM-04", "numbers", "Meeting 10:30 AM - 11:15 AM madhyalo undi.", "మీటింగ్ 10:30 AM - 11:15 AM మధ్యలో ఉంది.", True, ("AM",)),
    EvalCase("NUM-05", "numbers", "Version 2.1 lo 3 bugs fix chesamu.", "version 2.1 లో 3 bugs fix చేశాము.", True, ("Version", "bugs", "fix")),
    EvalCase("NUM-06", "numbers", "Nenu 500 rupees Google Pay lo pampanu.", "నేను 500 rupees Google Pay లో పంపాను.", True, ("rupees", "Google", "Pay")),
    EvalCase("NUM-07", "numbers", "Okati, rendu, moodu count cheyyi!", "ఒకటి, రెండు, మూడు count చేయి!", True, ("count",)),
    EvalCase("NUM-08", "numbers", "2027 January 1 nunchi new plan start avuthundi.", "2027 January 1 నుంచి new plan start అవుతుంది.", True, ("January", "new", "plan", "start")),
    EvalCase("NUM-09", "numbers", "Port 8787 lo FastAPI run cheyyi.", "port 8787 లో FastAPI run చేయి.", True, ("Port", "FastAPI", "run")),
    EvalCase("NUM-10", "numbers", "30 seconds lo transcription complete ayindi!", "30 seconds లో transcription complete అయింది!", True, ("seconds", "transcription", "complete")),

    # 7. Spelling variations & unseen / ambiguous words (10)
    EvalCase("VAR-01", "variations", "Nenu repu office ki veltanu.", "నేను రేపు ఆఫీసుకు వెళ్తాను.", True, ()),
    EvalCase("VAR-02", "variations", "Meeru eppudu vastaru?", "మీరు ఎప్పుడు వస్తారు?", True, ()),
    EvalCase("VAR-03", "variations", "Idi chaala bagundi!", "ఇది చాలా బాగుంది!", True, ()),
    EvalCase("VAR-04", "variations", "Ee roju pani ekkuva undi.", "ఈ రోజు పని ఎక్కువ ఉంది.", True, ()),
    EvalCase("VAR-05", "variations", "Naku idi telidu.", "నాకు ఇది తెలీదు.", True, ()),
    EvalCase("VAR-06", "variations", "Nuvvu tinnava?", "నువ్వు తిన్నావా?", True, ()),
    EvalCase("VAR-07", "variations", "Nenu taruvatha chestanu.", "నేను తర్వాత చేస్తాను.", True, ()),
    EvalCase("VAR-08", "variations", "Koncham fast ga cheppandi.", "కొంచెం fast గా చెప్పండి.", True, ("fast",)),
    EvalCase("VAR-09", "variations", "Meeru vellandi, nenu vastanu.", "మీరు వెళ్ళండి, నేను వస్తాను.", True, ()),
    EvalCase("VAR-10", "variations", "Ee vishayam gurunchi alochiddam.", "ఈ విషయం గురించి ఆలోచిద్దాం.", True, ()),

    # 8. Pure English negative tests (5)
    EvalCase("ENG-01", "pure_english", "Please review the React PR on GitHub before 5 PM.", "Please review the React PR on GitHub before 5 PM.", False, (), (), False),
    EvalCase("ENG-02", "pure_english", "I will go to the office tomorrow.", "I will go to the office tomorrow.", False, (), (), False),
    EvalCase("ENG-03", "pure_english", "The database migration passed all unit tests.", "The database migration passed all unit tests.", False, (), (), False),
    EvalCase("ENG-04", "pure_english", "Can you share the sprint report with the manager?", "Can you share the sprint report with the manager?", False, (), (), False),
    EvalCase("ENG-05", "pure_english", "Download the latest installer from the release page.", "Download the latest installer from the release page.", False, (), (), False),

    # 9. Native Telugu negative tests (5)
    EvalCase("TEL-01", "native_telugu", "నేను రేపు ఆఫీసుకు వెళ్తాను.", "నేను రేపు ఆఫీసుకు వెళ్తాను.", False, (), (), False),
    EvalCase("TEL-02", "native_telugu", "మీటింగ్ అయ్యాక నాకు కాల్ చేయి.", "మీటింగ్ అయ్యాక నాకు కాల్ చేయి.", False, (), (), False),
    EvalCase("TEL-03", "native_telugu", "ఈరోజు మధ్యాహ్నం డెమో ఉంది.", "ఈరోజు మధ్యాహ్నం డెమో ఉంది.", False, (), (), False),
    EvalCase("TEL-04", "native_telugu", "ప్రాజెక్ట్ రిపోర్ట్ పూర్తి చేశాను.", "ప్రాజెక్ట్ రిపోర్ట్ పూర్తి చేశాను.", False, (), (), False),
    EvalCase("TEL-05", "native_telugu", "ధన్యవాదాలు, రేపు కలుద్దాం.", "ధన్యవాదాలు, రేపు కలుద్దాం.", False, (), (), False),

    # 10. Hinglish negative tests (5)
    EvalCase("HIN-01", "hinglish", "Kal office jaakar project report complete kiya.", "Kal office jaakar project report complete kiya.", False, (), (), False),
    EvalCase("HIN-02", "hinglish", "Main aaj evening meeting mein join karunga.", "Main aaj evening meeting mein join karunga.", False, (), (), False),
    EvalCase("HIN-03", "hinglish", "Aap mujhe WhatsApp par link bhej dijiye.", "Aap mujhe WhatsApp par link bhej dijiye.", False, (), (), False),
    EvalCase("HIN-04", "hinglish", "Isko Tamil mein translate karo.", "Isko Tamil mein translate karo.", False, (), (), False),
    EvalCase("HIN-05", "hinglish", "Bhaiya, ye API endpoint kaam nahi kar raha hai.", "Bhaiya, ye API endpoint kaam nahi kar raha hai.", False, (), (), False),
]
