import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import registry

OFFICIAL = 'MORA RODRIGUEZ, TONNY XAVIER'


class NameCompletionTests(unittest.TestCase):
    def test_missing_surname_and_two_given_names_find_the_unique_member(self):
        for requested in ('Tonny Xavier Mora', 'Tonny Xavier', 'Tonny Xavier Mora Rodríguez'):
            self.assertEqual(registry.unique_name([OFFICIAL, 'PEREZ, DANIEL'], requested), OFFICIAL)

    def test_supplied_words_are_not_dropped_corrected_or_abbreviated(self):
        for requested in ('Tony Xavier Mora', 'Tonny Xavier Perez', 'Tonny X Mora', 'Tonny Xavier Mora Mora'):
            with self.assertRaises(ValueError):registry.unique_name([OFFICIAL], requested)

    def test_single_name_or_particles_cannot_expand(self):
        for requested in ('Tonny', 'Tonny de la'):
            with self.assertRaises(ValueError):registry.unique_name([OFFICIAL, 'DE LA TORRE, TONNY'], requested)

    def test_two_compatible_players_are_ambiguous_even_with_one_exact_short_name(self):
        for names in ([OFFICIAL, 'MORA GARCIA, TONNY XAVIER'], [OFFICIAL, 'MORA, TONNY XAVIER'], [OFFICIAL, OFFICIAL]):
            with self.assertRaises(ValueError):registry.unique_name(names, 'Tonny Xavier Mora')

    def test_accents_and_surname_order_keep_existing_matching(self):
        self.assertEqual(registry.unique_name(['GARCÍA, ÁLEX'], 'Alex Garcia'), 'GARCÍA, ÁLEX')


class MadridCompletedIdentityTests(unittest.TestCase):
    def request(self):
        return dict(name='Tonny Xavier Mora', federation='madrid', collaborator='Roberto Sierra',
                    source='https://www.rffm.es/fichaequipo/2733676', match_duration=90, age_category='juvenil')

    def client(self):
        class Fake:
            members = [{'nombre': OFFICIAL, 'cod_jugador': '22003423'}]
            profile = dict(nombre_jugador=OFFICIAL, codigo_jugador='22003423', nombre_temporada='2026-2027',
                           codigo_temporada='22', competiciones_participa=[dict(codequipo='2733676',
                               codigo_competicion='100', codgrupo='12', nombre_competicion='NACIONAL JUVENIL',
                               nombre_grupo='Grupo 12')])
            def get(self, url):return ''
            def next_props(self, url):
                if '/fichaequipo/' in url:
                    return {'team': dict(nombre_equipo="RIVAS FUTBOL CLUB 'A'", categoria='JUVENIL', jugadores_equipo=self.members)}
                return {'player': self.profile}
        return Fake()

    def resolve(self, client, request=None):
        with patch.dict(registry.ADAPTERS, {'madrid': lambda *args: {'matches': [{}]}}):
            return registry.resolve_player(request or self.request(), {'season': '2026-2027', 'players': []}, client)

    def test_tonny_short_name_resolves_to_real_licence_team_and_competition(self):
        result = self.resolve(self.client())
        self.assertEqual((result['official_name'], result['player_id'], result['team_id'], result['group_id']),
                         (OFFICIAL, '22003423', '2733676', '12'))
        self.assertEqual(result['collaborator'], 'Roberto Sierra')

    def test_conflicting_profile_or_wrong_team_is_rejected(self):
        for field, value in [('codigo_jugador', '999'), ('nombre_jugador', 'OTRO, TONNY')]:
            client = self.client();client.profile = copy.deepcopy(client.profile);client.profile[field] = value
            with self.assertRaises(ValueError):self.resolve(client)
        client = self.client();client.profile = copy.deepcopy(client.profile)
        client.profile['competiciones_participa'][0]['codequipo'] = '999'
        with self.assertRaises(ValueError):self.resolve(client)

    def test_linked_profile_requires_the_same_unique_member_and_licence(self):
        request = {**self.request(), 'player_source': 'https://www.rffm.es/fichajugador/22003423'}
        self.assertEqual(self.resolve(self.client(), request)['player_id'], '22003423')
        client = self.client();client.members = [{'nombre': OFFICIAL, 'cod_jugador': '999'}]
        with self.assertRaises(ValueError):self.resolve(client, request)
        client = self.client();client.members = [*client.members, {'nombre': 'MORA GARCIA, TONNY XAVIER', 'cod_jugador': '999'}]
        with self.assertRaises(ValueError):self.resolve(client, request)


if __name__ == '__main__':unittest.main()
