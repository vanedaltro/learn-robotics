"""Quantização da melhor rede com a regra do ESP-DL no ESP32-S3: escala simétrica e passo em potência de 2.

python -m sim.quantize          # erro das ações, menos de 1 minuto
python -m sim.quantize quedas   # robô andando com cada rede, 100 robôs por cena; politicas/quantizacao.json
python -m sim.quantize confirma # a finalista contra a original, 300 robôs novos; politicas/quantizacao_confirma.json

Os passos são potências de 2, então a conta em float64 dá o mesmo resultado da conta em inteiros, menos o detalhe
de como o chip arredonda os empates e aproxima a ELU. Isso só dá para conferir no próprio ESP32.
"""

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import cache

import numpy as np
from stable_baselines3 import PPO

from .body_bench import world
from .imu_exam import compare
from .imu_gaps import NETWORK, trial
from .memory_net import BASE, LATE, Memory
from .rl_train import FOLDER, VALIDATION

CALIBRATION = VALIDATION  # robôs já gastos: servem para medir as faixas, não para comparar redes
FIRST, ROBOTS, PART = VALIDATION + 5000, 100, 10
SCENES = "plano", "rampa", "lateral"
STATE = -15  # expoente do resumo da memória, que vai de -1 a 1
SITES = "entrada", "soma 1", "elu 1", "soma 2", "elu 2", "ação"


@dataclass(frozen=True)
class Bits:
    weights: int = 0  # 0 deixa em ponto flutuante
    signals: int = 0
    level: bool = False  # nivela os pesos da entrada antes de arredondar
    last: int = 0  # bits dos pesos da última camada; 0 usa o mesmo das outras
    rows: bool = False  # um passo por neurônio nas duas primeiras camadas, sem obrigar potência de 2


def rounded(x, bits, exponent):
    top = 2 ** (bits - 1)
    step = 2.0**exponent
    return np.clip(np.round(x / step), -top, top - 1) * step


def best_exponent(x, bits):
    """O passo que menos erra. Um passo menor corta os extremos, mas representa melhor o resto."""
    largest = int(np.ceil(np.log2(max(np.abs(x).max(), 1e-9) / (2 ** (bits - 1) - 1))))
    return min(range(largest - 4, largest + 1), key=lambda e: float(np.mean((rounded(x, bits, e) - x) ** 2)))


def row_exponents(weight, bits):
    """Um passo por linha, isto é, por neurônio. O expoente não é inteiro: a conversão é uma multiplicação real."""
    largest = np.log2(np.maximum(np.abs(weight).max(axis=1, keepdims=True), 1e-9) / (2 ** (bits - 1) - 1))
    options = [largest + np.log2(part) for part in np.linspace(0.4, 1, 25)]
    wrong = [((rounded(weight, bits, option) - weight) ** 2).sum(axis=1) for option in options]
    return np.choose(np.argmin(wrong, axis=0)[:, None], options)


@cache
def layers(name=NETWORK):
    """Pesos e desvios das três camadas do ator. O crítico não vai para o robô."""
    state = PPO.load(FOLDER / name, device="cpu").policy.state_dict()
    parts = "mlp_extractor.policy_net.0", "mlp_extractor.policy_net.2", "action_net"
    return [(state[f"{p}.weight"].double().numpy(), state[f"{p}.bias"].double().numpy()) for p in parts]


def leveling(name=NETWORK):
    """Potência de 2 por sinal de entrada. Multiplica o sinal e divide os pesos dele: a rede não muda.

    Sem isso, os poucos sinais com pesos grandes obrigam todos os outros a usar um passo grosso.
    """
    largest = np.abs(layers(name)[0][0]).max(axis=0)
    return 2.0 ** np.round(np.log2(largest / np.median(largest)))


def elu(x):
    return np.where(x > 0, x, np.expm1(np.minimum(x, 0)))


def forward(x, weights, touch=lambda site, x: x):
    x = touch(SITES[0], np.asarray(x, float))
    for i, (weight, bias) in enumerate(weights):
        x = touch(SITES[2 * i + 1], x @ weight.T + bias)
        if i < 2:
            x = touch(SITES[2 * i + 2], elu(x))
    return x


def signals(observations, name=NETWORK):
    """O que passa em cada ponto da rede exata, para escolher os passos."""
    seen = {}
    forward(observations, layers(name), lambda site, x: seen.setdefault(site, x))
    return seen


class Quantized:
    """Mesma chamada das redes do SB3, com pesos e sinais arredondados."""

    def __init__(self, bits, exponents, name=NETWORK, peak=1.0, tuning=None):
        """tuning são entradas da rede. Com elas, cada desvio compensa o erro médio que o arredondamento deixou."""
        self.bits, self.exponents, self.name = bits, exponents, name
        self.top = np.array([peak, 1, 1, 1])  # a maior ação. peak é o do torque comum, como em BodyEnv.PEAK
        (first, bias), *others = layers(name)
        self.scale = leveling(name) if bits.level else 1.0
        sizes = bits.weights, bits.weights, bits.last or bits.weights
        exact = [(first / self.scale, bias), *others]
        big = row_exponents if bits.rows else best_exponent
        find = big, big, best_exponent
        self.steps = [best(w, size) if size else None for best, size, (w, _) in zip(find, sizes, exact)]
        self.weights = [(rounded(w, size, step) if size else w, b)
                        for size, step, (w, b) in zip(sizes, self.steps, exact)]
        if tuning is not None:
            self._correct(np.asarray(tuning, float) * self.scale, exact)

    def _correct(self, x, exact):
        """Camada por camada: a média de cada soma volta a ser a da rede exata."""
        right = x
        for i, (weight, bias) in enumerate(exact):
            right, rough = right @ weight.T + bias, x @ self.weights[i][0].T + bias
            shift = (right - rough).mean(axis=0)
            self.weights[i] = self.weights[i][0], bias + shift
            right, x = elu(right), elu(rough + shift)

    def _signal(self, site, x):
        return rounded(x, self.bits.signals, self.exponents[site]) if self.bits.signals else x

    def act(self, observations):
        return forward(np.asarray(observations, float) * self.scale, self.weights, self._signal)

    def predict(self, observation, deterministic=True):
        return np.clip(self.act(observation), -self.top, self.top), None


class QuantizedMemory(Memory):
    """A GRU como o C a calcula: as três multiplicações em inteiros, com pesos de 8 bits e um passo por neurônio, e as
    curvas em 32 bits reais.

    As curvas são só 256 contas, e em ponto flutuante não perdem nada. steps são os expoentes de memory_steps. Como na
    placa, o resumo sai LATE decisões depois da leitura.
    """

    late = LATE

    def __init__(self, path, steps, bits=8):
        super().__init__(path)
        self.steps, self.scale = steps, memory_leveling(self.enter)
        self.weight_steps = [row_exponents(w, bits) for w in (self.enter / self.scale, self.new, self.old)]
        self.enter, self.new, self.old = (
            rounded(w, bits, e) for w, e in zip((self.enter / self.scale, self.new, self.old), self.weight_steps))

    def _enter(self, observation):
        return super()._enter(rounded(np.asarray(observation, float) * self.scale, 16, self.steps["entrada"]))

    def _gates(self, x):
        return np.split(self.new @ rounded(x, 16, self.steps["elu"]) + self.new_bias, 3), np.split(
            self.old @ rounded(self.state, 16, STATE) + self.old_bias, 3)


def memory_leveling(weight):
    """A mesma ideia de leveling, para a primeira camada da memória."""
    largest = np.abs(weight).max(axis=0)
    return 2.0 ** np.round(np.log2(largest / np.median(largest)))


def memory_steps(path, observations):
    """Os expoentes dos sinais da GRU, escolhidos nas entradas que a rede viu andando."""
    memory, seen = Memory(path), observations[:, :BASE].astype(float)
    return {"entrada": best_exponent(seen * memory_leveling(memory.enter), 16),
            "elu": best_exponent(np.array([memory._enter(row) for row in seen[::4]]), 16)}


def exponents(bits, seen, name=NETWORK):
    if not bits.signals:
        return {}
    if bits.level:
        seen = {**seen, SITES[0]: seen[SITES[0]] * leveling(name)}
    return {site: best_exponent(x, bits.signals) for site, x in seen.items()}


CASES = {
    "original": Bits(),
    "pesos 16, sinais 16": Bits(16, 16),
    "pesos 8, sinais 16": Bits(8, 16),
    "pesos 8, sinais 16, nivelada": Bits(8, 16, level=True),
    "pesos 8, sinais 8": Bits(8, 8),
    "pesos 8, sinais 8, nivelada": Bits(8, 8, level=True),
    "pesos 8 (última 16), sinais 16, nivelada": Bits(8, 16, True, 16),
    "pesos 8 (última 16), sinais 8, nivelada": Bits(8, 8, True, 16),
    "pesos 6, sinais 16, nivelada": Bits(6, 16, level=True),
    "pesos 4, sinais 16, nivelada": Bits(4, 16, level=True),
}


FINALIST = "pesos 8 (última 16), sinais 16, nivelada"


def record(job):
    """As entradas que a rede exata viu em um ensaio."""
    name, place, scene, seed = job
    env, seen = place(name, scene != "plano"), []
    exact = Quantized(CASES["original"], {}, name, env.PEAK)

    class Spy:
        def predict(self, observation, deterministic=True):
            seen.append(observation)
            return exact.predict(observation)

    trial(env, lambda env: Spy(), scene, seed)
    return np.array(seen)


def recordings(pool, name=NETWORK, place=world, scenes=SCENES):
    """Metade dos robôs escolhe os passos, a outra metade mede o erro. place cria o ambiente."""
    parts = [list(pool.map(record, [
        (name, place, scene, CALIBRATION + half + i) for scene in scenes for i in range(10)]))
             for half in (0, 10)]
    return [np.concatenate(part) for part in parts]


def run(job):
    case, steps, scene, first = job
    net, env = Quantized(CASES[case], steps), world(NETWORK, scene != "plano")
    return [trial(env, lambda env: net, scene, seed) for seed in range(first, first + PART)]


def errors(tuning, check):
    exact = np.clip(forward(check, layers()), -1, 1)
    for case, bits in CASES.items():
        net = Quantized(bits, exponents(bits, tuning))
        wrong = np.abs(np.clip(net.act(check), -1, 1) - exact)
        print(f"{case:42} erro médio {np.array2string(100 * wrong.mean(0), precision=2)} %"
              f"  99% {np.array2string(100 * np.quantile(wrong, 0.99, axis=0), precision=1)} %  {net.exponents}")


def falls(pool, tuning, file, cases, scenes, first, robots):
    """Roda só o que ainda não está no arquivo. Apague o arquivo para refazer tudo."""
    path = FOLDER / file
    results = json.loads(path.read_text()) if path.exists() else {}
    jobs = [(case, exponents(CASES[case], tuning), scene, first + i) for case in cases if case not in results
            for scene in scenes for i in range(0, robots, PART)]
    for (case, _, scene, _), part in zip(jobs, pool.map(run, jobs)):
        results.setdefault(case, {}).setdefault(scene, []).extend(part)
    path.write_text(json.dumps(results))
    for case in cases:
        for scene in scenes:
            runs, exact = results[case][scene], results["original"][scene]
            if sum(not lost for lost, _ in runs) < 2:
                print(f"{case:42} {scene:7} quase todos caíram")
                continue
            c = compare(runs, exact)
            print(f"{case:42} {scene:7} {c['quedas']:3d} quedas ({c['so_ele']}:{c['so_outro']}, p={c['p']:.4f})"
                  f"  {c['mm']:5.1f} mm  troca {c['troca']:+.1f} ± {c['margem']:.1f}", flush=True)


def main():
    with ProcessPoolExecutor(5) as pool:
        tuning, check = recordings(pool)
        tuning = signals(tuning)
        if "quedas" in sys.argv:
            falls(pool, tuning, "quantizacao.json", CASES, SCENES, FIRST, ROBOTS)
        elif "confirma" in sys.argv:
            falls(pool, tuning, "quantizacao_confirma.json", ("original", FINALIST), SCENES[1:], FIRST + ROBOTS, 300)
        else:
            errors(tuning, check)


if __name__ == "__main__":
    main()
