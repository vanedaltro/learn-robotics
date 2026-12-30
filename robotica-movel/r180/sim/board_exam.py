"""Quanto a rede da placa perde com pesos de 8 bits e com a conta da memória dividida entre quatro
decisões, nos robôs que a prova final já gastou.

python -m sim.board_exam     # 10.200 ensaios, uns 20 minutos; grava politicas/prova_memoria_dividida.json

A rede e a memória são as que sim/export_c.py leva para o C. prova_memoria_8bits.json é a mesma prova antes
da divisão. Não é outra prova final: os robôs não são novos.
"""

import json
from concurrent.futures import ProcessPoolExecutor

from .export_c import BOARD, finalist, finalist_memory
from .export_c import SCENES as TUNING
from .imu_exam import SCENES, compare
from .memory_net import world_for
from .quantize import recordings
from .real_exam import DOUBTFUL, FINAL, FINALISTS, PART, trials
from .rl_train import FOLDER

WHOLE = "8 bits, conta inteira"
RIVALS = {WHOLE: WHOLE, BOARD: "exata", **{name: label for name, label in FINALISTS.items() if name.startswith("imu")}}


def run(job):
    net, memory, scene, first = job
    env = world_for(BOARD, bool(SCENES[scene][1]))
    env.memory = memory
    return trials(env, lambda env: net, scene, first)


def main():
    before, results = json.loads((FOLDER / "prova_memoria.json").read_text()), {}
    before[WHOLE] = json.loads((FOLDER / "prova_memoria_8bits.json").read_text())
    with ProcessPoolExecutor(9) as pool:
        tuning, _ = recordings(pool, BOARD, world_for, TUNING)
        net, memory = finalist(tuning), finalist_memory(tuning)
        for scene in SCENES:
            count = 1800 if scene in DOUBTFUL else 600
            jobs = [(net, memory, scene, FINAL + i) for i in range(0, count, PART)]
            results[scene] = [run for part in pool.map(run, jobs) for run in part]
            (FOLDER / "prova_memoria_dividida.json").write_text(json.dumps(results))
            print(f"{scene}: {sum(fell for fell, _ in results[scene])} quedas em {count}")
            for name, label in RIVALS.items():
                c = compare(results[scene], before[name][scene])
                print(f"  {label:21} {sum(fell for fell, _ in before[name][scene]):4d} quedas (p={c['p']:.3f})"
                      f"  troca {c['troca']:+.1f} ± {c['margem']:.1f} mm", flush=True)


if __name__ == "__main__":
    main()
