"""Scores one job for one profile with plain code, so the same resume always gets the same score.

The score is the sum of four parts: skills give up to 50 points, experience 25, role 15 and city 10.
Every part is first measured from 0 to 100 percent. What we do not know gives the middle, 50 percent, and never a guess.
"""

import re

from profiles import BEGINNER, LEADS, SENIOR
from skills import same, with_included

WEIGHTS = {"skills": 50, "experience": 25, "role": 15, "city": 10}  # the most points of each part
UNKNOWN = 50  # percent

# Nobody gets a job recommended that does not fit. The search always finds jobs, also for a baker.
LOWEST = {"score": 50, "skills": 15, "experience": 10}  # points

ENOUGH_SKILLS = 5  # half of the real posts name so many or more. What a shorter post does not name is unknown
NICE_TO_HAVE = 20  # percent of the skills part. The skills that a job really needs give the other 80
OTHER_CITY, OTHER_COUNTRY = 30, 0
RELATED_ROLE = 60

LESS_FOR_A_MISSING_YEAR = 35  # so one year too few is close, and with two the job is not shown
LESS_FOR_A_YEAR_TOO_MUCH = 20
YEARS_OF_LEVEL = {"student": 0, "junior": 1, "mid": 4, "senior": 7, "lead": 9}  # when nobody says the years
MOST_FOR_BEGINNERS = 2  # a job for freshers has no upper end, but it is not for somebody with 9 years
LESS_FOR_A_LEVEL_DOWN = 20
LEVELS = {"student": 0, "junior": 0, "mid": 1, "senior": 2, "lead": 3}

INTERN = re.compile(r"(?i)\b(?:intern|interns|internship|co-op)\b")

# The same place under different names, and cities that are one region for somebody who looks for a job.
PLACES = {
    "bangalore": "bengaluru", "gurgaon": "delhi", "gurugram": "delhi", "noida": "delhi", "greater noida": "delhi",
    "new delhi": "delhi", "delhi ncr": "delhi", "ncr": "delhi", "ghaziabad": "delhi", "faridabad": "delhi",
    "navi mumbai": "mumbai", "thane": "mumbai", "bombay": "mumbai", "mumbai metropolitan region": "mumbai",
    "secunderabad": "hyderabad", "madras": "chennai", "calcutta": "kolkata", "cochin": "kochi", "poona": "pune",
    "trivandrum": "thiruvananthapuram", "mysore": "mysuru", "vizag": "visakhapatnam", "work from home": "remote",
}

FIELDS = {name: re.compile(rf"(?i)\b(?:{words})\b") for name, words in {
    "ai": r"ai|a\.i|artificial intelligence|gen ?ai|generative|agentic|llms?|nlp|ml|mlops|machine learning|deep learning|"
          r"computer vision|prompt engineer|forward deployed|fde|applied scientist|research scientist",
    "data science": r"data scien\w+|applied scientist|statistician|machine learning|ml",
    "data analysis": r"data analy\w+|analytics|business analyst|bi (?:analyst|developer|engineer)|business intelligence|"
                     r"reporting analyst",
    "data engineering": r"data engineer\w*|etl|big data|data platform|data architect|database\w*",
    "frontend": r"front[ -]?end|web|react|angular|vue|ui (?:developer|engineer)|javascript",
    "backend": r"back[ -]?end|web|python developer|java|node|api|php|django|\.net",
    "full stack": r"full[ -]?stack|mern|mean",
    "software": r"software|sde|sdet|programmer|application developer|developer",
    "mobile": r"mobile|android|ios|flutter|react native",
    "cloud": r"cloud|devops|devsecops|sre|site reliability|platform engineer\w*|infrastructure|systems? administrator",
    "testing": r"qa|test\w*|sdet|quality",
    "security": r"\w*security|penetration",
    "hardware": r"hardware|embedded|electronics|robot\w*|mechanical|firmware|iot",
    "product": r"product (?:manager|management|owner|ops|analyst|lead)|program manager|project manager|scrum master",
    "design": r"(?:ux|ui|product|graphic|visual) design\w*|designer",
    "marketing": r"marketing|growth|content (?:writer|creator|strategist|manager)|seo|social media|partnerships?",
    "sales": r"sales|pre-?sales|business development|account (?:manager|executive)|customer success",
    "operations": r"operations|founder'?s office|chief of staff",
    "people": r"hr|human resources|recruit\w*|talent acquisition",
    "finance": r"account(?:ant|ing)|audit\w*|tax|(?:finance|financial) (?:manager|executive|analyst|associate|officer|controller)",
}.items()}
NOT_TECHNICAL = {"product", "design", "marketing", "sales", "operations", "people", "finance"}
RELATED = {frozenset(pair.split(" + ")) for pair in (
    "ai + data science", "ai + software", "ai + backend", "ai + full stack", "ai + data engineering",
    "data science + data analysis", "data science + data engineering", "data analysis + data engineering",
    "software + frontend", "software + backend", "software + full stack", "software + mobile", "software + cloud",
    "software + testing", "full stack + frontend", "full stack + backend", "backend + data engineering",
    "backend + cloud", "cloud + data engineering", "cloud + security", "frontend + design", "frontend + mobile",
    "product + data analysis", "product + operations", "product + design", "marketing + sales", "sales + operations",
)}


def score(profile, job, needs, is_read=False):
    """Return the four parts, the score, and which skills the person has and has not.

    Before the post is read, we only have a few words from the search. They do not tell how much the post names.
    """
    must, nice = needs["must_have_skills"], needs["nice_to_have_skills"]
    skills, matched, missing = skills_part(profile["skills"], must, nice)
    if is_read:
        skills = with_unknown(skills, len(must) + len(nice))
    wanted = years_wanted(job, needs)
    experience = experience_part(years_of(profile), wanted)
    if wanted[1] is None:
        experience = min(experience, level_part(profile["level"], needs["level"]))
    points = {
        "skills": points_of("skills", skills),
        "experience": points_of("experience", experience),
        "role": points_of("role", role_part(profile["roles"], [job.title] if fields_of([job.title]) else needs["roles"])),
        "city": points_of("city", city_part(profile["city"], needs["city"], job.country)),
    }
    return {**{f"{name}_score": one for name, one in points.items()}, "score": sum(points.values()),
            "matched_skills": matched, "missing_skills": missing}


def points_of(part, percent):
    """Rounded down, so that a job never gets over a limit by rounding, and the four parts add up to the score."""
    return WEIGHTS[part] * percent // 100


def fits(result):
    return (result["score"] >= LOWEST["score"] and result["skills_score"] >= LOWEST["skills"]
            and result["experience_score"] >= LOWEST["experience"])


def skills_part(have, must, nice):
    """A need such as "Python or Java" is met by one of them. Only what the job really needs is called missing."""
    have = with_included(have)

    def is_met(need):
        return any(same(one) in have for one in need.split(" or "))

    matched, missing = [need for need in must if is_met(need)], [need for need in must if not is_met(need)]
    also = [need for need in nice if is_met(need)]
    if must and nice:
        points = round((100 - NICE_TO_HAVE) * len(matched) / len(must) + NICE_TO_HAVE * len(also) / len(nice))
    elif must or nice:
        points = round(100 * len(matched + also) / len(must or nice))
    else:
        points = UNKNOWN
    names = [next(one for one in need.split(" or ") if same(one) in have) for need in matched + also]
    return points, list(dict.fromkeys(names)), missing


def with_unknown(percent, named):
    """Three of three skills are less proof than nine of nine. What is unknown gives the middle, but it never helps."""
    unknown = max(0, ENOUGH_SKILLS - named)
    return min(percent, round((percent * (ENOUGH_SKILLS - unknown) + UNKNOWN * unknown) / ENOUGH_SKILLS))


def years_of(profile):
    return profile["years"] if profile["years"] is not None else YEARS_OF_LEVEL.get(profile["level"])


def years_wanted(job, needs):
    """The least and the most years. None: nobody knows, or there is no end."""
    least, most = needs["min_years"], most_years(job.experience)
    if least is None:
        least = {"student": 0, "junior": 0, "senior": YEARS_OF_LEVEL["senior"], "lead": YEARS_OF_LEVEL["lead"]
                 }.get(needs["level"])
    if most is None and least == 0:
        most = 1 if needs["level"] == "student" else MOST_FOR_BEGINNERS
    return least, most


def least_years(experience):
    """"3-7 yrs" and "3+ yrs" begin with 3. "Fresher" says nothing, because it can also mean that no years are named."""
    found = re.match(r"(\d+)(?:\s*-\s*\d+|\+)?\s*yrs?", experience or "")
    return int(found[1]) if found else None


def most_years(experience):
    found = re.match(r"\d+\s*-\s*(\d+)\s*yrs?", experience or "")
    return int(found[1]) if found else None


def experience_part(years, wanted):
    least, most = wanted
    if years is None or least is None:
        return UNKNOWN
    if years < least:
        return max(0, round(100 - LESS_FOR_A_MISSING_YEAR * (least - years)))
    if most is not None and years > most:
        return max(0, round(100 - LESS_FOR_A_YEAR_TOO_MUCH * (years - most)))
    return 100


def level_part(mine, wanted):
    """"2+ years" names no upper end, but a lead does not look for a job at the beginning. Each level down costs points.

    A level above the own one costs nothing here, because the years already say whether the person can do the job.
    """
    if mine is None or wanted is None:
        return 100
    return 100 - LESS_FOR_A_LEVEL_DOWN * max(0, LEVELS[mine] - LEVELS[wanted])


def level_of(title, min_years):
    """The words of the title count first. "Fresher" jobs with a title such as "Head of Technology" are no beginner jobs."""
    for level, words in (("student", INTERN), ("lead", LEADS), ("senior", SENIOR), ("junior", BEGINNER)):
        if words.search(title):
            return level
    if min_years is None:
        return None
    return "senior" if min_years >= 6 else "mid" if min_years >= 3 else "junior"


def role_part(mine, titles):
    """Compare fields of work and not words, because "Web Developer" and "Frontend Engineer" are nearly the same."""
    my_fields, job_fields = fields_of(mine), fields_of(titles)
    if my_fields & job_fields:
        return 100
    if any(frozenset((one, other)) in RELATED for one in my_fields for other in job_fields):
        return RELATED_ROLE
    return UNKNOWN if not mine or not job_fields else 0


def fields_of(titles):
    """An "AI Product Manager" works in product and not in AI."""
    found = {name for name, words in FIELDS.items() if any(words.search(title) for title in titles)}
    return found & NOT_TECHNICAL or found


def city_part(mine, cities, country):
    here = places_in(cities)
    if "remote" in here:
        return 100
    if country and "india" not in country.casefold():
        return OTHER_COUNTRY
    if not mine or not here:
        return UNKNOWN
    return 100 if places_in(mine) & here else OTHER_CITY


def places_in(cities):
    """"Gurgaon, Pune" becomes {"delhi", "pune"}."""
    return {PLACES.get(city, city) for one in (cities or "").split(",") if (city := one.strip().casefold())}
