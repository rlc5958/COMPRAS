-- COMPRAS02 - rol exclusivamente de lectura; ejecutar como propietario en Neon.
-- Crear o rotar la contraseña del rol delta_compras_lectura SOLO en el panel seguro de Neon.
DO $$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='delta_compras_lectura') THEN
  CREATE ROLE delta_compras_lectura LOGIN;
 END IF;
END $$;
GRANT CONNECT ON DATABASE neondb TO delta_compras_lectura;
GRANT USAGE ON SCHEMA public TO delta_compras_lectura;
GRANT SELECT ON TABLE public.solicitudes_compras_demo TO delta_compras_lectura;
REVOKE INSERT,UPDATE,DELETE,TRUNCATE ON TABLE public.solicitudes_compras_demo FROM delta_compras_lectura;
ALTER ROLE delta_compras_lectura SET default_transaction_read_only = on;
SELECT has_table_privilege('delta_compras_lectura','public.solicitudes_compras_demo','SELECT') AS puede_leer,
       has_table_privilege('delta_compras_lectura','public.solicitudes_compras_demo','INSERT') AS puede_insertar,
       has_table_privilege('delta_compras_lectura','public.solicitudes_compras_demo','UPDATE') AS puede_actualizar;
