"""The only file that talks to the Alumnx Jobs portal. It uses MCP, the common way for programs to offer tools.

search_by_resume and search_by_keyword return jobs as simple records. No other tool can be called: the portal also has
post_job, which creates a real submission.
The link of the portal is a secret, and errors and logs of libraries can hold it. So no log message is kept from
inside a call, and every problem ends as one JobsError with our own words.

No search gives the description of a job. read_pages takes it from the public page behind the job link.
"""

import asyncio
import json
import os
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from http.client import HTTPException

from quiet import no_logs
from settings import JOB_PAGE_SECONDS, JOBS_PER_SEARCH, JOBS_TIME_LIMIT_SECONDS, JOBS_WAIT_SECONDS, MAX_JOB_LENGTH

LINK = "ALUMNX_MCP_URL"
BY_RESUME = "search_jobs_by_resume"
BY_KEYWORD = "search_jobs_by_keyword"
TOOLS = (BY_RESUME, BY_KEYWORD)

# The portal answers with a text and not with fields. One job looks like this:
#   1. **Title** at Company
#      Experience: 3-7 yrs | Location: Pune, India | Chennai, India | Skills: Python, SQL
#      Apply: https://alumnx.com/jobs/1a2b3c4d
NEXT_JOB = re.compile(r"(?m)^(?=\d+\. \*\*)")
FIRST_LINE = re.compile(r"\d+\. \*\*(.+)\*\*(?: at (.+))?")
NEXT_FIELD = re.compile(r" \| (?=[A-Z][\w ]*: )")  # "|" also separates places, but they have no name before them
JOB_LINK = re.compile(r"https://alumnx\.com/jobs/\w+")
NO_JOBS = "No active jobs found"
NO_PLACE = "Not specified"
JOB_DATA = re.compile(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.DOTALL)  # made for search engines
MAX_PAGE_BYTES = 500_000
PAGES_AT_ONCE = 8


class JobsError(Exception):
    """The portal gave no usable answer. The message never holds the link, the resume or words of the portal."""


@dataclass(frozen=True)
class Job:
    """One job in the words of the portal. None means that the portal did not say it, so we do not guess."""

    title: str
    link: str
    company: str | None  # only in a search by resume
    city: str | None  # several cities are joined with commas
    country: str | None
    mode: str | None  # remote, office or hybrid, only in a search by keyword
    experience: str | None  # such as "3-7 yrs" or "Fresher"
    skills: tuple[str, ...] | None  # at most five, only in a search by resume
    description: str | None = None  # no search gives it


def search_by_resume(text):
    """Find jobs for a resume, from which name, email, phone and links were removed. It always finds some jobs."""
    return _jobs(_call(BY_RESUME, {"resumeText": text, "topN": JOBS_PER_SEARCH}))


def search_by_keyword(keyword):
    """Find jobs that have exactly these words in the title or the description.

    The portal repeats the keyword in its reply. As one line, it can never look like a job there.
    """
    return _jobs(_call(BY_KEYWORD, {"keyword": " ".join(keyword.split()), "topN": JOBS_PER_SEARCH}))


def read_pages(links):
    """Return what the public page of each job says. A page that did not answer is missing."""
    links = [link for link in links if JOB_LINK.fullmatch(link)]
    with ThreadPoolExecutor(PAGES_AT_ONCE) as threads:
        return {link: page for link, page in zip(links, threads.map(_page, links)) if page is not None}


def _page(link):
    """Return {"text": ..., "remote": ...}. About 1 in 20 pages has no data, so its text is empty."""
    try:
        with urllib.request.urlopen(link, timeout=JOB_PAGE_SECONDS) as reply:
            page = reply.read(MAX_PAGE_BYTES).decode("utf-8", "replace")
        found = [json.loads(data) for data in JOB_DATA.findall(page)]
    except (OSError, ValueError, HTTPException):
        return None
    job = next((one for one in found if isinstance(one, dict) and one.get("@type") == "JobPosting"), {})
    text = re.sub(r"<[^>]{1,200}>", " ", str(job.get("description") or ""))
    return {"text": " ".join(text.split())[:MAX_JOB_LENGTH], "remote": job.get("jobLocationType") == "TELECOMMUTE"}


def _call(tool, inputs):
    """Return the portal's reply. A search changes nothing there, so a failed try may simply be repeated once."""
    for wait in (JOBS_WAIT_SECONDS, None):
        try:
            with no_logs():
                return asyncio.run(_send(tool, inputs))
        except JobsError:
            raise
        except Exception as error:
            problem = JobsError(f"The jobs portal gave no usable answer ({_name(error)})")
        # Raised out here, so that it does not carry the original error, which can hold the link.
        if wait is None:
            raise problem
        time.sleep(wait)


async def _send(tool, inputs):
    """The only place that calls a tool. Any other name is stopped here, before anything is sent."""
    if tool not in TOOLS:
        raise JobsError(f"Only {BY_RESUME} and {BY_KEYWORD} may be called")
    link = os.environ.get(LINK, "").strip()
    if not link:
        raise JobsError(f"{LINK} is missing in backend/.env")

    from mcp import Client  # loaded only now, because it would make the backend wake up slower

    async with asyncio.timeout(JOBS_TIME_LIMIT_SECONDS):
        # The portal does not describe its results, so there is nothing to compare them with.
        async with Client(link, validate_tool_results=False) as portal:
            return await portal.call_tool(tool, inputs)


def _name(error):
    """Return the name of the error and nothing else. The library packs errors into groups, so look inside."""
    while isinstance(error, ExceptionGroup):
        error = error.exceptions[0]
    return type(error).__name__


def _jobs(reply):
    """Turn the reply into records. Only the portal's own sentence means "no jobs", never a reply we cannot read."""
    if reply.is_error:
        raise JobsError("The jobs portal refused the search")
    text = "\n".join(block.text for block in reply.content if block.type == "text")
    if text.startswith(NO_JOBS):
        return []
    jobs = [job for part in NEXT_JOB.split(text)[1:] if (job := _job(part))]
    if not jobs:
        raise JobsError("The jobs portal answered in a new form, which we cannot read")
    return jobs


def _job(text):
    """Read one job. Without the portal's own link it is left out, so no other link can reach a visitor."""
    first, *others = (line.strip() for line in text.strip().split("\n"))
    head = FIRST_LINE.fullmatch(first)
    fields = dict(field.split(": ", 1) for line in others for field in NEXT_FIELD.split(line) if ": " in field)
    if not head or not JOB_LINK.fullmatch(fields.get("Apply", "")):
        return None
    city, country = _places(fields.get("Location", NO_PLACE))
    return Job(
        title=head[1],
        link=fields["Apply"],
        company=head[2],
        city=city,
        country=country,
        mode=fields.get("Mode"),
        experience=fields.get("Experience"),
        skills=tuple(fields["Skills"].split(", ")) if "Skills" in fields else None,
    )


def _places(text):
    """Return the cities and the countries. The portal always knows the country, so one word alone is a country."""
    places = [place.rsplit(", ", 1) for place in text.split(" | ") if place != NO_PLACE]
    cities = dict.fromkeys(place[0] for place in places if len(place) == 2)
    countries = dict.fromkeys(place[-1] for place in places)
    return ", ".join(cities) or None, ", ".join(countries) or None
