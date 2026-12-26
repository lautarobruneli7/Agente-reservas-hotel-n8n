-- Base del RAG: correr en el SQL Editor de Supabase
create extension if not exists vector with schema extensions;

create table if not exists documentos (
  id bigint generated always as identity primary key,
  fuente text not null,              -- de qué documento salió
  contenido text not null,           -- el texto del fragmento
  embedding extensions.vector(1024)  -- el vector de ese texto
);

alter table documentos enable row level security;

create or replace function buscar_documentos(
  consulta extensions.vector(1024),
  cantidad int default 3
)
returns table (fuente text, contenido text, similitud float)
language sql stable
set search_path = public, extensions
as $$
  select fuente, contenido, 1 - (embedding <=> consulta) as similitud
  from documentos
  order by embedding <=> consulta
  limit cantidad;
$$;
