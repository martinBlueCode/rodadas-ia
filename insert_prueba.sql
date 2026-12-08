-- Rodada de PRUEBA (no es real). Se ejecuta en el SQL Editor de Supabase.
insert into public.rodadas
    (fecha, ruta, tipo, km, desnivel_m, tiempo, velocidad_promedio_kmh, gpx)
values
    ('2026-12-06', 'PRUEBA', 'Urbana', 40.0, 100, '02:00:00', 20.0, 'prueba.gpx');

-- Para verla:
select * from public.rodadas where fecha = '2026-12-06';

-- Para borrarla (ejecutar aparte). El filtro por ruta evita borrar la rodada real de ese día:
-- delete from public.rodadas where fecha = '2026-12-06' and ruta = 'PRUEBA';
