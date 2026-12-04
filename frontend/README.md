# Dashboard Métier — Streamlit (Python)

Tableau de bord interactif consommant exclusivement l'API REST FastAPI (`API_BASE_URL`).

## Fonctionnalités couvertes

- **Indicateurs KPI** : total véhicules, disponibles (estimé), batterie moyenne, véhicules critiques (`< 20 %`), désactivés, réservés, autonomie moyenne, météo Paris et date de dernière ingestion.
- **Cas d'usage prioritaire en 1 clic** : case à cocher « Uniquement batterie critique (< 20 %) » dans la barre latérale.
- **Carte interactive de Paris (Folium)** : code couleur rouge (`< 20 %`), orange (`20–40 %`), vert (`≥ 40 %`) et fiche détaillée au clic.
- **Graphiques interactifs (Plotly)** :
  - Répartition des niveaux de batterie (histogramme)
  - Catégories de charge (Critique / Faible / Correct)
  - Distribution des autonomies (km)
  - Répartition des statuts (Disponible / Désactivé / Réservé)
  - Répartition par type de véhicule
  - Évolution de la batterie moyenne (séries temporelles Cassandra)
  - Évolution du nombre de véhicules critiques `< 20 %` (séries temporelles Cassandra)
- **Filtres & actualisation** : plage batterie, autonomie min, disponibilité, type de véhicule, fenêtre historique, rafraîchissement manuel ou automatique (60 s).

## Lancement local

```bash
pip install -r frontend/requirements-python.txt
streamlit run frontend/app.py
```
