import requests
import json
from collections import defaultdict, Counter

BASE_URL = "https://b0s0kwos00g48ow8cg0skg4w.89.116.111.143.sslip.io/"
endpoints = [
	"cours",
	"inscriptions",
	"notes"
]

def main():
	retrieveData()
	processData()

def processData():
	with open("cours.json", "r", encoding="utf-8") as f:
		cours_data = json.load(f)
	with open("inscriptions.json", "r", encoding="utf-8") as f:
		inscriptions_data = json.load(f)
	with open("notes.json", "r", encoding="utf-8") as f:
		notes_data = json.load(f)

	# Indexation rapide
	cours_by_mnemonique = {c["mnemonique"]: c for c in cours_data}
	notes_by_student_course = defaultdict(list)
	for note in notes_data:
		notes_by_student_course[(note['matricule'], note['mnemonique'])].append(note)

	# Indexation des inscriptions par étudiant/année
	inscriptions_by_student_year = defaultdict(list)
	for ins in inscriptions_data:
		key = (ins['matricule'], ins['annee_etude'])
		inscriptions_by_student_year[key].append(ins)

	# Création du rapport d’erreurs
	errors = []

	# 1. DUPLICATA_NOTE
	for (matricule, mnemo), notes in notes_by_student_course.items():
		if len(notes) > 1:
			# Trouver une année potentielle (la première où l'inscription existe)
			annee = None
			for (m, a), ins_list in inscriptions_by_student_year.items():
				for ins in ins_list:
					if m == matricule:
						cours_codes = []
						if ins['cours_json'] and ins['cours_json'] != "null":
							try:
								cours_codes = json.loads(ins['cours_json'])
							except Exception:
								pass
						if mnemo in cours_codes:
							annee = ins['annee_etude']
							break
				if annee:
					break
			errors.append({
				"type": "DUPLICATA_NOTE",
				"matricule": matricule,
				"annee": annee,
				"detail": f"{len(notes)} notes trouvées pour {mnemo} (ids: {[n['id'] for n in notes]})"
			})

	# 2. COURS_INCONNU, NOTE_SANS_CREDIT, INSCRIPTION_SANS_COURS
	cours_valides = set(c["mnemonique"] for c in cours_data)
	for ins in inscriptions_data:
		matricule = ins['matricule']
		annee = ins['annee_etude']
		cours_codes = []
		if ins['cours_json'] and ins['cours_json'] != "null":
			try:
				cours_codes = json.loads(ins['cours_json'])
			except Exception:
				pass
		# INSCRIPTION_SANS_COURS
		if not cours_codes:
			errors.append({
				"type": "INSCRIPTION_SANS_COURS",
				"matricule": matricule,
				"annee": annee,
				"detail": "cours_json vide ou null"
			})
		for code in cours_codes:
			if code not in cours_by_mnemonique:
				errors.append({
					"type": "COURS_INCONNU",
					"matricule": matricule,
					"annee": annee,
					"detail": f"Cours inconnu pour mnémonique {code}"
				})
			else:
				credit = cours_by_mnemonique[code].get('credit')
				# NOTE_SANS_CREDIT : note pour ce cours, mais crédit <= 0 ou manquant
				notes = notes_by_student_course.get((matricule, code), [])
				for note in notes:
					if not isinstance(credit, (int, float)) or credit is None or credit <= 0:
						errors.append({
							"type": "NOTE_SANS_CREDIT",
							"matricule": matricule,
							"annee": annee,
							"detail": f"Cours {code} avec note mais crédit invalide ({credit})"
						})

	# 3. NOTE_SANS_INSCRIPTION
	# (note présente pour un cours non inscrit par l’étudiant dans cours_json de n'importe quelle année)
	all_inscriptions = set()
	for ins in inscriptions_data:
		matricule = ins['matricule']
		annee = ins['annee_etude']
		cours_codes = []
		if ins['cours_json'] and ins['cours_json'] != "null":
			try:
				cours_codes = json.loads(ins['cours_json'])
			except Exception:
				pass
		for code in cours_codes:
			all_inscriptions.add((matricule, code))
	for note in notes_data:
		key = (note['matricule'], note['mnemonique'])
		if key not in all_inscriptions:
			errors.append({
				"type": "NOTE_SANS_INSCRIPTION",
				"matricule": note['matricule'],
				"annee": None,
				"detail": f"Note sur {note['mnemonique']} sans inscription à ce cours"
			})

	# --- Génération de la sortie principale (output.json) ---
	result = []
	for ins in inscriptions_data:
		matricule = ins['matricule']
		nom = ins['nom']
		prenom = ins['prenom']
		annee_etude = ins['annee_etude']
		cours_codes = []
		if ins['cours_json'] and ins['cours_json'] != "null":
			try:
				cours_codes = json.loads(ins['cours_json'])
			except Exception:
				pass
		details = []
		ects_total_inscrits = 0
		ects_total_reussis = 0
		somme_ponderee = 0
		credits_pour_moyenne = 0
		toutes_notes_presentes = True

		for code in cours_codes:
			cours = cours_by_mnemonique.get(code)
			note_obj = notes_by_student_course.get((matricule, code), [])
			note = note_obj[0]['note'] if note_obj else None
			credit = cours['credit'] if cours else None
			if credit:
				ects_total_inscrits += credit
			details.append({
				"mnemonique": code,
				"intitule": cours['intitule'] if cours else None,
				"credit": credit,
				"titulaire": cours['titulaire'] if cours else None,
				"note": note
			})
			if note is not None and credit:
				somme_ponderee += note * credit
				credits_pour_moyenne += credit
				if note >= 10:
					ects_total_reussis += credit
			if note is None:
				toutes_notes_presentes = False

		moyenne_ponderee = round(somme_ponderee / credits_pour_moyenne, 2) if credits_pour_moyenne > 0 else None
		reussite = False
		if ects_total_reussis >= 60:
			reussite = True
		elif toutes_notes_presentes and moyenne_ponderee is not None and moyenne_ponderee >= 10:
			reussite = True

		result.append({
			"matricule": matricule,
			"nom": nom,
			"prenom": prenom,
			"annee_etude": annee_etude,
			"ects_total_inscrits": ects_total_inscrits,
			"ects_total_reussis": ects_total_reussis,
			"moyenne_ponderee": moyenne_ponderee,
			"reussite": reussite,
			"details": details
		})

	# Sauvegarde
	with open("output.json", "w", encoding="utf-8") as f:
		json.dump(result, f, ensure_ascii=False, indent=4)
	with open("rapport_erreurs.json", "w", encoding="utf-8") as f:
		json.dump(errors, f, ensure_ascii=False, indent=4)
	print(f"Résultat principal: output.json ({len(result)} étudiants)")
	print(f"Rapport d’erreurs: rapport_erreurs.json ({len(errors)} anomalies)")

def retrieveData():
	for endpoint in endpoints:
		url = BASE_URL + endpoint
		print(f"Fetching data from {url}")
		response = requests.get(url)
		if response.status_code != 200:
			print(f"Error: Received status code {response.status_code}")
			exit(1)
		try:
			data = response.json()
			with open(endpoint + ".json", "w", encoding="utf-8") as f:
				json.dump(data, f, ensure_ascii=False, indent=4)
			print(f"Data successfully written to {endpoint}.json")
		except json.JSONDecodeError:
			print("Error: Response is not in JSON format")
			exit(1)

main()
