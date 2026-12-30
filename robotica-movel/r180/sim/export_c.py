"""Escreve a rede quantizada em C, só com inteiros, para rodar no ESP32.

python -m sim.export_c     # menos de 1 minuto

Grava em firmware/controlador/src os pesos da rede (rede_dados.h) e da memória (memoria_dados.h), as medidas do robô
(controle_dados.h),
os ganhos do LQR e do PID (classicos_dados.h), as matrizes do MPC (mpc_dados.h) e o modelo do não linear
(nmpc_dados.h).
Em firmware/rede_esp32/src vai a rede original em 32 bits, com entradas e respostas certas, para o teste de tempo.
"""

from concurrent.futures import ProcessPoolExecutor

import numpy as np

from . import imu_env, legs
from .arena import HORIZON, PLAN_PERIOD
from .aware_mpc import MOST, SWING
from .body_bench import controller
from .body_env import HALF, MAX_SPEED, MAX_TURN, MIDDLE, SAFE, SLEW, SMOOTH, TURN
from .imu_exam import LQR
from .memory_env import SPAN
from .memory_net import BASE, EVERY, NAMES, SIZE, memory_path, world_for
from .model import ROOT
from .mpc import D, b, g
from .quantize import (
    STATE,
    Bits,
    Quantized,
    QuantizedMemory,
    exponents,
    layers,
    memory_steps,
    recordings,
    signals,
)
from .real_env import HEATING, PEAK, STEADY
from .rl_env import LIMIT, TICKS
from .sensor_bench import kd, kp, period, radius, theta_eq, track
from .single_env import NEAR
from .terrain_env import SLIP

FOLDER = ROOT / "firmware" / "controlador" / "src"
TIMING = ROOT / "firmware" / "rede_esp32" / "src"
BOARD = "corpo_imu_memoria_ladeira_ppo_0"  # a rede da placa: a candidata que passou na prova final
SCENES = "plano", "rampa", "lombada", "queda", "lateral"  # onde os passos da quantização são escolhidos
PID = "imu pid 24 2 3 8"  # o melhor de politicas/arena.json
MPC = "imu mpc+soma"  # os ajustes das provas dos cadernos 24 a 27
NMPC = "imu nmpc+estima"  # ajustado no robô realista, com picos de 35 mN·m
BITS = Bits(weights=8, signals=16, level=True, last=16, rows=True)
SAMPLES = 8
OFFSET = 128  # somado aos pesos de 8 bits. rede.c desconta


def whole(x, exponent):
    return np.round(np.asarray(x) / 2.0**exponent).astype(int)


def array(kind, name, values):
    values = np.ravel(values)
    text = [f"{v:.9e}f" for v in values] if kind == "float" else [str(v) for v in values]
    lines = [", ".join(text[i:i + 16]) for i in range(0, len(text), 16)]
    return f"static const {kind} {name}[{len(text)}] = {{\n" + ",\n".join(lines) + "};\n"


def weights(name, values, step):
    """Pesos de 8 bits com +128. Alinhados, porque o C lê quatro de cada vez."""
    return "__attribute__((aligned(4))) " + array("uint8_t", name, whole(values, step) + OFFSET)


TOP = "// Gerado por python -m sim.export_c. Não edite.\n#pragma once\n#include <stdint.h>\n"


def defines(pairs):
    return "".join(f"#define {name} {f'{value:.9e}f' if isinstance(value, float) else value}\n"
                   for name, value in pairs.items())


def robot_header():
    """As constantes de body_env, imu_env e single_env que o controlador repete em C."""
    speed = imu_env.SpeedFilter()
    numbers = dict(
        PERIODO=period, DECISAO=TICKS * period, RAIO=radius, BITOLA=track, DESACORDO=SLIP, EQUILIBRIO=theta_eq,
        TORQUE_MAX=LIMIT, TORQUE_PICO=PEAK, TORQUE_FIRME=STEADY, AQUECE=HEATING, TORQUE_GIRO=TURN,
        VELOCIDADE_MAX=MAX_SPEED, GIRO_MAX=MAX_TURN,
        SERVO_MIN=legs.LOW, SERVO_MAX=legs.HIGH, SERVO_SEGURO=SAFE, SERVO_MEIO=MIDDLE, SERVO_METADE=HALF,
        SERVO_PASSO=SLEW, SERVO_SUAVE=SMOOTH, PERNA_CURTA=legs.SHORT, PERNA_LONGA=legs.LONG,
        IMU_ALTURA=imu_env.BOARD[2], GRAUS_6=np.radians(6), GRAUS_20=np.radians(20),
        FILTRO_GANHO=speed.gain, FILTRO_APRENDE=speed.learn, FILTRO_LIMITE=speed.gate)
    counts = dict(FILTRO_PACIENCIA=speed.patience, TABELA=len(legs.TABLE_Q))
    return (TOP + defines({name: float(value) for name, value in numbers.items()}) + defines(counts)
            + array("float", "SOMA_MAX", SPAN) + array("float", "PERTO", NEAR)
            + array("float", "TABELA_CANELA", legs.TABLE_SHIN) + array("float", "TABELA_PERNA", legs.TABLE_LENGTH))


def classic_header():
    """Os ganhos do LQR e do PID das provas e a soma do MPC, tirados dos próprios controladores em Python."""
    env = imu_env.ImuEnv()
    lqr, pid, mpc, nmpc = (controller(name)(env) for name in (LQR, PID, MPC, NMPC))
    schedule, loop = lqr.base.schedule, pid.loop.cfg
    numbers = dict(
        PERIODO=period, TORQUE_MAX=LIMIT, TORQUE_PICO=PEAK, TORQUE_GIRO=TURN, SERVO_MEIO=MIDDLE, SERVO_METADE=HALF,
        PERNA_CURTA=legs.SHORT, PERNA_LONGA=legs.LONG, RUMO_KP=kp, RUMO_KD=kd,
        LQR_ALAVANCA=lqr.base.lever, LQR_KI=lqr.gain, LQR_SOMA_MAX=SPAN[0], MPC_KI=mpc.gain, MPC_SOMA_MAX=SPAN[0],
        NMPC_KI=nmpc.gain,
        PID_POSICAO=pid.position, PID_VELOCIDADE_MAX=0.35, PID_VELOCIDADE_KP=loop["speed_kp_rad_s_m"],
        PID_VELOCIDADE_KI=loop["speed_ki_rad_m"], PID_INCLINA_MAX=np.radians(loop["pitch_offset_limit_deg"]),
        PID_KP=loop["pitch_kp_Nm_rad"], PID_KD=loop["pitch_kd_Nm_s_rad"],
        PID_FILTRO=-np.expm1(-loop["pitch_period_s"] / loop["gyro_filter_s"]))
    return (TOP + defines({name: float(value) for name, value in numbers.items()})
            + defines(dict(PERNAS=len(schedule.lengths), PID_CADA=pid.every, MPC_CADA=TICKS))
            + array("float", "EQUILIBRIOS", schedule.equilibria) + array("float", "LQR_GANHOS", schedule.gains))


def mpc_header():
    """As matrizes do MPC das provas. O plano minimiza u'Hu/2 + f'u, com f = estado·MPC_ESTADO - pedido·MPC_PEDIDO."""
    plan = controller(MPC)(imu_env.ImuEnv()).base
    pull = plan.forced.T @ plan.weights.W
    position, speed = pull[:, ::4], pull[:, 1::4]
    # A posição pedida é a soma das velocidades até ali
    asked = position @ np.tril(np.ones((HORIZON, HORIZON))) * PLAN_PERIOD + speed
    tables = dict(MPC_H=plan.H, MPC_H_INVERSA=np.linalg.inv(plan.H), MPC_ESTADO=pull @ plan.free, MPC_PEDIDO=asked,
                  MPC_A=plan.weights.A, MPC_B=plan.weights.B)
    return TOP + defines(dict(TORQUE_MAX=float(LIMIT))) + "".join(array("float", *table) for table in tables.items())


def nmpc_header():
    """O pêndulo, os pesos e os tempos do MPC não linear. As retas ele calcula na hora."""
    plan = controller(NMPC)(imu_env.ImuEnv())
    numbers = dict(
        NL_MASSA=D[0, 0], NL_INERCIA=D[1, 1], NL_ML=SWING, NL_GRAVIDADE=g, NL_RAIO=radius, NL_ATRITO=b,
        NL_TORQUE=plan.weights.R, NL_LIMITE=PEAK, NL_PERIODO=period, NL_PASSO=PLAN_PERIOD,
        NL_APRENDE=period / plan.settle, NL_FORCA_MAX=MOST[0], NL_MOMENTO_MAX=MOST[1])
    return (TOP + defines({name: float(value) for name, value in numbers.items()}) + defines(dict(NL_ATRASO=plan.lag))
            + array("float", "NL_PESOS", np.diag(plan.weights.W)[:4])
            + array("float", "NL_FIM", plan.weights.W[-4:, -4:]))


def real_header(net, inputs):
    out = [TOP, defines(dict(EXEMPLOS=len(inputs), ACAO_PICO=float(net.top[0])))]
    for i, (weight, bias) in enumerate(layers(net.name)):
        out += [array("float", f"REAIS{i + 1}", weight), array("float", f"DESVIOS_REAIS{i + 1}", bias)]
    out += [array("float", "EXEMPLO_ENTRADA", inputs), array("float", "EXEMPLO_ACAO", net.predict(inputs)[0])]
    return "".join(out)


def header(net):
    """Constantes e pesos. `*_PASSO` é o expoente do passo: valor = inteiro · 2^passo.

    CONTA1 e CONTA2 têm um número por neurônio, que leva a soma inteira dele direto para o passo da soma.
    """
    signal = net.exponents
    entering = signal["entrada"], signal["elu 1"], signal["elu 2"]
    inputs = net.weights[0][0].shape[1]
    totals = [weight + entry for weight, entry in zip(net.steps, entering)]
    out = [TOP, defines(dict(
        ENTRADAS=inputs, OCULTA=256, ACOES=4, ACAO_PICO=float(net.top[0]),
        SOMA1_PASSO=signal["soma 1"], ELU1_PASSO=signal["elu 1"],
        SOMA2_PASSO=signal["soma 2"], ELU2_PASSO=signal["elu 2"],
        CONTA3_PASSO=totals[2]))]
    out.append(array("float", "ESCALA", np.broadcast_to(net.scale, inputs) / 2.0 ** signal["entrada"]))
    for i, (weight, bias) in enumerate(net.weights[:2], start=1):
        unit = signal[f"soma {i}"]
        out += [weights(f"PESOS{i}", weight, net.steps[i - 1]),
                array("float", f"CONTA{i}", 2.0 ** (totals[i - 1] - unit)),
                array("float", f"DESVIOS{i}", bias / 2.0**unit)]
    weight, bias = net.weights[2]
    out += [array("int16_t", "PESOS3", whole(weight, net.steps[2])),
            array("int32_t", "DESVIOS3", whole(bias, totals[2]))]
    # ELU dos negativos: de -16 a 0 em passos de 1/32, valores em 2^-15
    out.append(array("int16_t", "ELU", whole(np.expm1(np.arange(-512, 1) / 32), -15)))
    return "".join(out)


def finalist(tuning):
    return Quantized(BITS, exponents(BITS, signals(tuning, BOARD), BOARD), BOARD, PEAK / LIMIT, tuning)


def finalist_memory(tuning):
    path = memory_path(NAMES.match(BOARD)[1])
    return QuantizedMemory(path, memory_steps(path, tuning))


def memory_header(memory):
    """Pesos da GRU em 8 bits, com +128. M_CONTA é quanto vale uma unidade da soma inteira de cada neurônio."""
    signals_in = memory.steps["entrada"], memory.steps["elu"], STATE
    out = [TOP, defines(dict(M_ENTRADAS=BASE, M_TAMANHO=SIZE, M_CADA=EVERY)), defines(dict(
        M_ESCALA_ELU=2.0 ** -memory.steps["elu"], M_ESCALA_RESUMO=2.0**-STATE)),
        array("float", "M_ESCALA", memory.scale / 2.0 ** memory.steps["entrada"])]
    parts = (("ENTRA", memory.enter, memory.enter_bias), ("NOVA", memory.new, memory.new_bias),
             ("ANTIGA", memory.old, memory.old_bias))
    for (name, weight, bias), step, signal in zip(parts, memory.weight_steps, signals_in):
        out += [weights(f"M_PESOS_{name}", weight, step), array("float", f"M_CONTA_{name}", 2.0 ** (step + signal)),
                array("float", f"M_DESVIOS_{name}", bias)]
    return "".join(out)


def headers(tuning):
    """Todos os arquivos gerados do controlador: {nome: texto}. tuning são entradas da rede, para escolher os passos."""
    return {"rede_dados.h": header(finalist(tuning)), "memoria_dados.h": memory_header(finalist_memory(tuning)),
            "controle_dados.h": robot_header(), "classicos_dados.h": classic_header(), "mpc_dados.h": mpc_header(),
            "nmpc_dados.h": nmpc_header()}


def main():
    with ProcessPoolExecutor(5) as pool:
        tuning, check = recordings(pool, BOARD, world_for, SCENES)
    inputs = check[np.linspace(0, len(check) - 1, SAMPLES).astype(int)]
    for name, text in headers(tuning).items():
        (FOLDER / name).write_text(text)
    (TIMING / "rede_real_dados.h").write_text(real_header(finalist(tuning), inputs))


if __name__ == "__main__":
    main()
