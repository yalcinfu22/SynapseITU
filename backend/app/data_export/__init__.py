"""Export of a user's personal data as one zip file (#140, first phase).

Each module gives one exporter for its own tables (``service.Exporter``). The service checks
the password again, runs every exporter in one transaction and builds the zip with a README
in Turkish and English (``archive.py``). Areas without an exporter yet are named in the README.
"""
