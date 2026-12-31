"""One standard name for every skill, with plain code: "HTML5, CSS3" becomes HTML and CSS, and "ReactJS" becomes React.

Models and people write the same skill in many ways. Without this, the same resume would get another score each time.
A skill that is not in the list keeps its own name.
"""

import re

# The standard name, then other ways to write it. Big and small letters, spaces, dots and hyphens do not matter, and
# neither do "js" and a version at the end: ReactJS, React.js, React 18 and Python3 need no line of their own.
NAMES = """
JavaScript: js, es6, ecmascript, vanilla js
TypeScript: ts
Go: golang, go lang
C++: cpp
C#: csharp, c sharp
R: r programming, r language
Shell: bash, shell scripting, bash scripting
Python, Java, C, Rust, Kotlin, Swift, PHP, Ruby, Scala, Dart, MATLAB, Perl
HTML, CSS, Bootstrap, jQuery, Redux, React, React Native, Angular, Vue, Svelte, GraphQL, Three.js, WebSockets
Sass: scss
Tailwind CSS: tailwind
Next.js: next
Node.js: node
Express: express framework
REST APIs: rest, api, apis, rest api, restful api, restful apis, restful services, restful web services, api development, \
api integration, web services
FastAPI, Flask, Laravel, gRPC, OAuth, Microservices, Streamlit, Gradio
Django: django rest framework, drf
Spring Boot: spring, spring framework, springboot framework
.NET: dotnet, .net core, .net framework, asp.net, asp.net core
Ruby on Rails: rails, ror
SQL: structured query language, sql queries
PostgreSQL: postgres
SQL Server: ms sql, mssql, ms sql server, microsoft sql server, t-sql
Oracle: oracle db, oracle database, pl/sql
MongoDB: mongo
Elasticsearch: elastic, elastic search
Relational Databases: relational database, rdbms, dbms, databases, database
NoSQL, MySQL, SQLite, Redis, Firebase, Supabase, Snowflake, BigQuery, DynamoDB, Cassandra, Databricks, Neo4j
AWS: amazon web services, aws cloud
Azure: microsoft azure, ms azure, azure cloud
Google Cloud: gcp, google cloud platform
Cloud: cloud platforms, cloud computing, cloud technologies, cloud infrastructure, cloud services, cloud-native
Docker: containerization
Kubernetes: k8s
CI/CD: cicd, ci, ci/cd pipelines, continuous integration
Terraform, Ansible, Jenkins, GitHub Actions, GitLab CI, DevOps, Git, GitHub, GitLab, RabbitMQ, Nginx
Linux: unix
Kafka: apache kafka
Spark: apache spark, pyspark
Airflow: apache airflow
Hadoop, dbt, Microsoft Fabric
ETL: elt, etl pipelines, etl/elt
Data Pipelines: data pipeline
Data Engineering, Data Warehousing, Data Science, Data Modeling
Pandas, NumPy, SciPy, Matplotlib, Seaborn, TensorFlow, Keras, PyTorch, OpenCV, XGBoost, CUDA
scikit-learn: sklearn, scikit
Jupyter: jupyter notebook, jupyter notebooks
Hugging Face: huggingface transformers, transformers
Machine Learning: ml, ai/ml, ml/ai, aiml, applied machine learning, machine learning models, ml algorithms, ml models
Deep Learning: dl, neural networks
NLP: natural language processing, deep nlp
Computer Vision: image processing
Statistics: statistical analysis, probability and statistics
Data Analysis: data analytics, analytics, data analyst, exploratory data analysis, eda
Data Visualization: data visualisation, dashboards, dashboarding
Excel: ms excel, microsoft excel, advanced excel
Power BI: powerbi, microsoft power bi
Tableau, Looker
AI: artificial intelligence
Generative AI: genai, gen ai
LLM: llms, large language model, large language models, llm apis, llm applications, llm integration, llm frameworks
RAG: retrieval augmented generation, retrieval / rag, rag pipelines, graphrag
AI Agents: agentic ai, ai agent, agents, llm agents, agentic systems, agentic workflows, agentic automation, \
multi-agent systems, multi-agent orchestration, agent orchestration, agentic applications
Prompt Engineering: prompting, prompt design
LLM Fine-tuning: fine-tuning, fine-tuning llms, model fine-tuning, lora, peft, lora/peft, qlora
LangChain, LangGraph, LlamaIndex, CrewAI, AutoGen, Semantic Kernel, Embeddings, MLflow, n8n, vLLM, Vertex AI, LLMOps, MLOps
MCP: model context protocol
Tool Calling: function calling, tool/function calling
Vector Databases: vector database, vector db, vector dbs, vector search, vector stores
OpenAI API: openai, openai apis
AWS Bedrock: bedrock, amazon bedrock
Amazon SageMaker: sagemaker, aws sagemaker
LLM Evaluation: ai evaluation, llm evaluations, evals, agent evals, agent evaluation, evaluation
Speech-to-Text: asr, stt, speech recognition
Text-to-Speech: tts
Recommender Systems: recommendation systems, recommendation engines
Reinforcement Learning: rl
System Design, Distributed Systems, Agile, Jira, Figma, Postman, Selenium, pytest, Jest, Playwright, Android, Flutter
Data Structures and Algorithms: dsa, data structures, algorithms, data structures & algorithms
OOP: object oriented programming, object-oriented programming
Software Testing: testing, qa, manual testing
Test Automation: automation testing, automated testing
UX Design: ux, ui/ux, ux/ui, ui/ux design
UI Design: ui
iOS: native ios, ios development
Backend: backend development, backend engineering, back end, back end development
Frontend: frontend development, frontend engineering, front end, front end development, web development
Full Stack: full stack development, full stack engineering, full stack web development
Software Engineering: software development
Programming: coding, programming fundamentals, coding fundamentals
Product Management: product manager
"""
STACKS = {
    "mern": ("MongoDB", "Express", "React", "Node.js"), "mean": ("MongoDB", "Express", "Angular", "Node.js"),
}
# Who knows one of the skills on the right also knows the skill on the left.
INCLUDED = {
    "JavaScript": "React, React Native, Angular, Vue, Svelte, Next.js, Node.js, Express, TypeScript, jQuery, Three.js",
    "React": "Next.js, Redux",
    "Node.js": "Express",
    "Python": "FastAPI, Django, Flask, Pandas, NumPy, scikit-learn, PyTorch, Streamlit, pytest",
    "Java": "Spring Boot",
    "HTML": "React, Angular, Vue, Next.js, Bootstrap",
    "CSS": "Bootstrap, Tailwind CSS, Sass",
    "SQL": "PostgreSQL, MySQL, SQL Server, Oracle, SQLite, Snowflake, BigQuery",
    "Relational Databases": "PostgreSQL, MySQL, SQL Server, Oracle, SQLite",
    "NoSQL": "MongoDB, DynamoDB, Cassandra, Redis, Firebase",
    "REST APIs": "FastAPI, Django, Flask, Express, Spring Boot",
    "Backend": "FastAPI, Django, Flask, Express, Spring Boot, Laravel, Ruby on Rails",
    "Frontend": "React, Angular, Vue, Next.js",
    "Cloud": "AWS, Azure, Google Cloud",
    "Git": "GitHub, GitLab",
    "CI/CD": "Jenkins, GitHub Actions, GitLab CI",
    "ETL": "Airflow",
    "Data Pipelines": "Airflow, ETL, Spark, Data Engineering",
    "Machine Learning": "scikit-learn, Deep Learning, XGBoost",
    "Deep Learning": "PyTorch, TensorFlow, Keras",
    "Data Analysis": "Pandas, Power BI, Tableau",
    "Data Visualization": "Power BI, Tableau, Matplotlib, Seaborn, Looker",
    "AI": "Machine Learning, Generative AI",
    "Generative AI": "LLM",
    "LLM": "RAG, LangChain, LangGraph, LlamaIndex, Prompt Engineering, LLM Fine-tuning, AI Agents, OpenAI API, LLMOps",
    "AI Agents": "LangGraph, CrewAI, AutoGen",
    "Vector Databases": "RAG",
    "Embeddings": "RAG, Vector Databases",
    "Test Automation": "Selenium, Playwright, pytest, Jest",
    "Software Testing": "Test Automation",
    "Programming": "Python, Java, JavaScript, C, C++, C#, Go, Rust, Kotlin, PHP, Ruby, Scala",
}
ALWAYS_BETWEEN = re.compile(r"[,;|•\n()\[\]]")  # these signs always stand between two skills
MAYBE_BETWEEN = re.compile(r"(?i)\s*/\s*|\s+(?:and|or|&)\s+|\s*\+\s*(?=[a-z])")  # these only if a part is a known skill
VERSION = re.compile(r"(?:v?\d+(?:x|\d)*)$")
NORMAL_WORDS = frozenset("""agents ai analytics api apis backend c ci cloud coding dashboards database databases elastic
evaluation excel express frontend git go next node programming r rest scala shell spring swift testing ui""".split())


def _key(name):
    """What two ways of writing have in common. + and # stay, because C, C++ and C# are different."""
    return re.sub(r"[\s._\-–’'\"]+", "", name.casefold())


def _read_names():
    """All ways to write a skill, and the standard name of each."""
    found = {}
    for line in NAMES.strip().splitlines():
        names, _, others = line.partition(": ")
        found |= {name: name for name in names.split(", ")}
        found |= {other: names for other in others.split(", ") if other}
    return found


SPELLINGS = _read_names()
KNOWN = {_key(spelling): name for spelling, name in SPELLINGS.items()}
ALSO_KNOWS = {}  # each skill -> the skills that it includes
for wide, narrow in INCLUDED.items():
    for one in narrow.split(", "):
        ALSO_KNOWS.setdefault(one, set()).add(wide)


def known(name):
    """Return the standard name, or None when the list does not have this skill."""
    key = _key(name)
    without_version = VERSION.sub("", key)
    for form in (key, key.removesuffix("s"), without_version, without_version.removesuffix("js")):
        if form in KNOWN:
            return KNOWN[form]
    return None


def standard(names):
    """Split joined skills, turn each one into its standard name, and remove what comes twice."""
    found = {}
    for name in names:
        for one in _split(name):
            found.setdefault(same(one), one)
    return list(found.values())


def same(name):
    """Two skills are the same when this is equal: "Vector databases" and "vector database"."""
    key = _key(known(name) or name)
    return key.removesuffix("s") if len(key) > 3 else key


def with_included(names):
    """Everything that somebody with these skills knows: PostgreSQL also means SQL, and LangGraph also means LLM."""
    found, new = set(), set(standard(names))
    while new:
        found |= new
        new = {wide for one in new for wide in ALSO_KNOWS.get(one, ())} - found
    return {same(one) for one in found}


def parts_of(name):
    return [part.strip() for part in ALWAYS_BETWEEN.split(name) if part.strip()] or [name]


def _split(name):
    name = name.strip(" \n\t.:;,|•*–-")
    if not name or known(name):
        return [known(name)] if name else []
    parts = parts_of(name)
    if len(parts) == 1:
        parts = MAYBE_BETWEEN.split(name)
        if not any(map(known, parts)):
            parts = [name]
    if len(parts) > 1:
        return [one for part in parts for one in _split(part)]
    words = name.split()
    if words[0].casefold() in STACKS:
        return list(STACKS[words[0].casefold()])
    if len(words) > 1 and all(map(known, words)):
        return [known(word) for word in words]
    return [" ".join(words)]


def stands_in(words, text):
    """Whole words only, so "Java" does not stand in "JavaScript". A word can be cut at the end of a line."""
    pattern = re.escape(" ".join(words.split())).replace(r"\-", r"\- ?")
    return bool(pattern and re.search(rf"(?i)(?<!\w){pattern}(?![\w+#])", text))


def named_in(text):
    """Every skill of the list that a sentence names. A word such as "next" or "excel" is often no skill there."""
    text = " ".join(text.split())
    return {name for spelling, name in SPELLINGS.items() if spelling.casefold() not in NORMAL_WORDS and stands_in(spelling, text)}
