-- All tables. Safe to run twice: it only creates what is missing and never deletes a visitor's data.
-- To change a table that already exists, add an "alter table" at the end.

create extension if not exists vector with schema extensions;

-- A random id only: no name, email or phone.
create table if not exists visitors (
    id uuid primary key default gen_random_uuid()
);

create table if not exists conversations (
    id uuid primary key default gen_random_uuid(),
    visitor_id uuid not null references visitors on delete cascade,
    title text not null default 'New chat',
    summary text not null default '',
    last_message_at timestamptz not null default now()
);
create index if not exists conversations_by_visitor on conversations (visitor_id, last_message_at desc);

create table if not exists messages (
    id bigint generated always as identity primary key,
    conversation_id uuid not null references conversations on delete cascade,
    role text not null check (role in ('user', 'assistant')),
    text text not null,
    topic text,
    answered boolean, -- null: no question about Alumnx, or we could not check. Only false is an unanswered question
    sources jsonb not null default '[]' check (jsonb_typeof(sources) = 'array'),
    created_at timestamptz not null default now()
);
create index if not exists messages_by_conversation on messages (conversation_id, id);

-- No vector index: the Knowledge Base is small, and reading every row finds the exact best matches.
create table if not exists kb_sections (
    id bigint generated always as identity primary key,
    version text not null,
    position integer not null check (position >= 0),
    heading text not null,
    text text not null,
    embedding extensions.vector(768) not null,
    keywords tsvector generated always as (
        setweight(to_tsvector('english', heading), 'A') || setweight(to_tsvector('english', text), 'B')
    ) stored,
    unique (version, position)
);
create index if not exists kb_sections_by_keyword on kb_sections using gin (keywords);

-- One per visitor. The resume text and file are never stored.
create table if not exists profiles (
    visitor_id uuid primary key references visitors on delete cascade,
    skills text[] not null default '{}',
    years numeric(3, 1) check (years between 0 and 60),
    level text check (level in ('student', 'junior', 'mid', 'senior', 'lead')),
    roles text[] not null default '{}',
    city text,
    updated_at timestamptz not null default now()
);

create table if not exists job_needs (
    link text primary key check (link ~ '^https?://'),
    must_have_skills text[] not null default '{}',
    nice_to_have_skills text[] not null default '{}',
    min_years numeric(3, 1) check (min_years between 0 and 60),
    level text check (level in ('student', 'junior', 'mid', 'senior', 'lead')),
    roles text[] not null default '{}',
    city text,
    read_at timestamptz not null default now()
);

create table if not exists job_matches (
    id bigint generated always as identity primary key,
    message_id bigint not null references messages on delete cascade,
    job_link text not null check (job_link ~ '^https?://'),
    title text not null,
    score smallint not null check (score between 0 and 100),
    skills_score smallint not null check (skills_score between 0 and 100),
    experience_score smallint not null check (experience_score between 0 and 100),
    role_score smallint not null check (role_score between 0 and 100),
    city_score smallint not null check (city_score between 0 and 100),
    missing_skills text[] not null default '{}',
    unique (message_id, job_link)
);

-- "set null" keeps the cost when a chat is deleted, but forgets whose chat it was.
create table if not exists model_calls (
    id bigint generated always as identity primary key,
    conversation_id uuid references conversations on delete set null,
    message_id bigint references messages on delete set null,
    step text not null,
    model text not null,
    input_tokens integer not null check (input_tokens >= 0),
    cached_tokens integer not null default 0 check (cached_tokens >= 0),
    output_tokens integer not null check (output_tokens >= 0),
    cost_usd numeric(14, 10) not null check (cost_usd >= 0),
    ms integer not null check (ms >= 0),
    created_at timestamptz not null default now()
);
create index if not exists model_calls_by_conversation on model_calls (conversation_id);
create index if not exists model_calls_by_message on model_calls (message_id);

-- One human row and one ai row per answer. Only the ai is unsure, so only the ai has a confidence.
create table if not exists feedback (
    id bigint generated always as identity primary key,
    message_id bigint not null references messages on delete cascade,
    source text not null check (source in ('human', 'ai')),
    rating text not null check (rating in ('happy', 'neutral', 'not_happy')),
    confidence real check (confidence between 0 and 1),
    created_at timestamptz not null default now(),
    unique (message_id, source),
    check ((source = 'ai') = (confidence is not null))
);

-- Row level security with no policies: Supabase's public API can read and write nothing.
-- The backend still works, because it connects as the owner of the tables.
alter table visitors enable row level security;
alter table conversations enable row level security;
alter table messages enable row level security;
alter table kb_sections enable row level security;
alter table profiles enable row level security;
alter table job_needs enable row level security;
alter table job_matches enable row level security;
alter table model_calls enable row level security;
alter table feedback enable row level security;

-- The id of the last message that the summary covers.
alter table conversations add column if not exists summarized_until bigint not null default 0;

-- The page gives every visitor's message an id, and an answer points to its question.
-- "unique" means: the same message is never saved twice and never answered twice, whatever the code does.
alter table messages add column if not exists sent_id uuid unique;
alter table messages add column if not exists answer_to bigint unique references messages on delete cascade;

-- It only remembered the daily limits of the backup models, which are gone.
drop table if exists daily_limits;

-- Job matching. "work" is one sentence about what the person does there. Skills such as "Python or Java" need only one.
alter table job_needs add column if not exists work text not null default '';
alter table job_matches add column if not exists company text;
alter table job_matches add column if not exists place text;
alter table job_matches add column if not exists experience text;
alter table job_matches add column if not exists matched_skills text[] not null default '{}';
alter table job_matches add column if not exists reason text not null default '';

-- The profile that was made from each resume, so the same resume always gives the same profile and the same scores.
-- The fingerprint is a hash: nobody can turn it back into the resume, and the row does not say whose resume it was.
create table if not exists resume_readings (
    fingerprint text primary key,
    skills text[] not null,
    years numeric(3, 1),
    level text,
    roles text[] not null,
    city text,
    read_at timestamptz not null default now()
);
alter table resume_readings enable row level security;

-- A resume is read before its chat exists. The visitor's next job search takes over this cost.
alter table model_calls add column if not exists visitor_id uuid references visitors on delete set null;
create index if not exists model_calls_by_visitor on model_calls (visitor_id);

-- A chat of our own tests, such as the 40 questions. The dashboard leaves it out, and its cost counts as our own.
alter table conversations add column if not exists is_test boolean not null default false;
