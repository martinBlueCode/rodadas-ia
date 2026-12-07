-- Tabla de rodadas para Supabase (PostgreSQL).
-- Mismas columnas que datos/rodadas.csv. Se ejecuta una vez en el SQL Editor de Supabase.

create table public.rodadas (
    fecha                   date          primary key,   -- no se repite: una rodada por día
    ruta                    text          not null,
    tipo                    text          not null check (tipo in ('Cerro', 'Urbana')),
    km                      numeric(4, 1) not null check (km between 35 and 100),
    desnivel_m              integer       not null,
    tiempo                  interval      not null,      -- duración, p. ej. 04:59:00
    velocidad_promedio_kmh  numeric(3, 1) not null,
    gpx                     text          not null       -- archivo de la ruta, p. ej. 2026-01-01.gpx
);

-- Solo lectura para los visitantes
alter table public.rodadas enable row level security;

create policy "Visitantes solo pueden leer"
    on public.rodadas
    for select
    to anon, authenticated
    using (true);

revoke all    on public.rodadas from anon, authenticated;
grant  select on public.rodadas to   anon, authenticated;
