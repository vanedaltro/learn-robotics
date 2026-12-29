import ctypes
import shutil
import socket
import threading
import unittest
from dataclasses import replace

import numpy as np

from sim.aware_mpc import advance
from sim.body_bench import controller
from sim.body_env import Body
from sim.export_c import MPC, NMPC, PID, finalist, finalist_memory, headers
from sim.hil import inside, scenario, trial
from sim.imu_env import GRAVITY, ImuEnv
from sim.imu_exam import LQR
from sim.legs import LONG, SHORT
from sim.mpc import box_qp
from sim.pilotar import DEAD, PUSHES, Drive, Pilot, soften
from sim.placa import CONTROLLERS, STEP, Local, Wifi, frame, parse
from sim.real_env import HEATING, PEAK, STEADY
from sim.rl_env import LIMIT, period

INPUTS = np.random.default_rng(0).normal(0, 1, (300, 360)).astype(np.float32)
INPUTS[:, 296:] = np.tanh(INPUTS[:, 296:])  # o resumo da memória vai de -1 a 1


def quiet(script):
    """No lugar do painel: chama script a cada decisão e não manda nada pela rede."""
    class Quiet:
        falls = [0] * len(CONTROLLERS)

        def __call__(self, *args):
            script(*args)

        def commands(self):
            return []

    return Quiet()


def weaker(data):
    """Os clássicos com outro ganho na integral do LQR."""
    return data["classicos_dados.h"].replace("#define LQR_KI ", "#define LQR_KI 0.5f * ")


class FrameTest(unittest.TestCase):
    def test_frame_survives_noise_and_arrives_in_pieces(self):
        message = frame(STEP, b"abc")
        found, rest = parse(b"boot\xa5" + message[:4])
        self.assertIsNone(found)
        found, rest = parse(rest + message[4:] + b"resto")
        self.assertEqual((found, rest), ((STEP, b"abc"), b"resto"))

    def test_damaged_frame_is_ignored(self):
        broken = bytearray(frame(STEP, b"abc"))
        broken[5] ^= 1
        found, _ = parse(bytes(broken) + frame(STEP, b"xyz"))
        self.assertEqual(found, (STEP, b"xyz"))


class PilotTest(unittest.TestCase):
    def test_wish_arrives_after_the_look_ahead_and_with_the_training_ramp(self):
        pilot = Pilot()
        pilot.wish.speed = 1.0
        for _ in range(pilot.ROWS - 1):
            pilot.advance()
        self.assertEqual(pilot.rows[0][3], 0)
        pilot.advance()
        self.assertAlmostEqual(pilot.rows[0][3], 0.5 * 0.008)
        for _ in range(200):
            pilot.advance()
        self.assertAlmostEqual(pilot.rows[0][3], 0.25)

    def test_legs_stay_in_range(self):
        pilot = Pilot()
        for legs, limit in ((1, LONG), (-1, SHORT)):
            pilot.wish.legs = legs
            for _ in range(400):
                pilot.advance()
            self.assertAlmostEqual(pilot.rows[0][5], limit)

    def test_stick_has_no_step_at_the_dead_zone(self):
        self.assertEqual(soften(DEAD), 0)
        self.assertAlmostEqual(soften(DEAD + 0.01), 0.01 / (1 - DEAD))
        self.assertAlmostEqual(soften(-1), -1)


@unittest.skipUnless(shutil.which("cc"), "sem compilador C")
class ControllerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Em pasta temporária: estes passos vêm de ruído e não devem chegar à placa
        cls.data = headers(INPUTS)
        cls.board = Local(cls.data)

    @classmethod
    def tearDownClass(cls):
        cls.board.close()

    def test_c_builds_the_same_inputs_as_the_training(self):
        # Robôs que não passam rente ao limiar de roda patinando. Ali o C, que deriva o ângulo, pode decidir diferente
        for scene, seed in (("plano", 3), ("rampa", 5), ("lateral", 6)):
            env, options = scenario(scene, seed)
            seen, _ = env.reset(seed=seed, options=options)
            reply = self.board.start(env.readings[-1], env.request(), env.command[0])
            for _ in range(400):
                np.testing.assert_allclose(self.board.inputs(), seen, atol=0.01, err_msg=scene)
                reply = env.obey(self.board, reply)
                seen, _, fell, _, _ = env.outcome
                self.assertFalse(fell)

    def test_c_remembers_and_acts_like_the_python_network(self):
        """A memória e a rede de 8 bits, decisão a decisão, com as entradas que o próprio C montou."""
        net, memory = finalist(INPUTS), finalist_memory(INPUTS)
        for scene, seed in (("plano", 3), ("lateral", 6)):
            env, options = scenario(scene, seed)
            env.reset(seed=seed, options=options)
            memory.reset()  # um ensaio novo começa sem lembrar do anterior
            reply = self.board.start(env.readings[-1], env.request(), env.command[0])
            for _ in range(400):
                inputs = self.board.inputs()
                summary = memory(inputs)
                np.testing.assert_allclose(self.board.memory(), summary, atol=2e-3, err_msg=scene)
                action = net.predict(np.r_[inputs, self.board.memory()])[0]
                np.testing.assert_allclose(reply.action, action, atol=5e-3, err_msg=scene)
                reply = env.obey(self.board, reply)
            self.assertGreater(np.abs(summary).max(), 0.1)

    def test_memory_goes_on_while_a_classic_drives(self):
        """Ao assumir, a rede já conhece o robô. A leitura do meio, que só os clássicos têm, não conta como decisão."""
        memory = finalist_memory(INPUTS)
        env, options = scenario("plano", 3)
        env.reset(seed=3, options=options)
        self.addCleanup(setattr, self.board, "choice", 0)
        self.board.choice = 1
        reply = self.board.start(env.readings[-1], env.request(), env.command[0])
        for step in range(200):
            np.testing.assert_allclose(self.board.memory(), memory(self.board.inputs()), atol=2e-3, err_msg=step)
            self.board.choice = int(step < 150)
            reply = env.obey(self.board, reply)

    def test_c_classics_act_like_the_python_ones_of_the_exams(self):
        """Mesmos sensores, decisão a decisão, a cada 4 ms."""
        for choice, name in ((1, LQR), (2, PID), (3, MPC), (4, NMPC)):
            for scene, seed in (("plano", 3), ("rampa", 4)):
                env, options = scenario(scene, seed)
                env.PEAK = top = PEAK / LIMIT if name == NMPC else 1.0
                env.reset(seed=seed, options=options)
                python, wrong = controller(name)(env), []
                move = env._actuate

                def compare(action):
                    wrong.append(np.abs(np.clip(python(env), [-top, -1, -1, -1], [top, 1, 1, 1]) - action).max())
                    move(action)

                env._actuate, self.board.choice = compare, choice
                self.addCleanup(setattr, self.board, "choice", 0)
                reply = self.board.start(env.readings[-1], env.request(), env.command[0])
                for _ in range(300):
                    self.assertEqual(reply.controller, choice)
                    reply = env.obey(self.board, reply)
                    if env.outcome[2] or reply.halt:  # o PID tomba nesta rampa, e a segurança corta antes do fim
                        break
                self.assertGreater(len(wrong), 200, (name, scene))
                self.assertLess(max(wrong), 0.01, (name, scene))

    def test_controllers_can_change_while_the_robot_moves(self):
        env, options = scenario("plano", 3)
        env.reset(seed=3, options=options)
        self.addCleanup(setattr, self.board, "choice", 0)
        reply = self.board.start(env.readings[-1], env.request(), env.command[0])
        for step in range(900):
            self.board.choice = step // 60 % len(CONTROLLERS)
            reply = env.obey(self.board, reply)
            self.assertEqual(reply.controller, self.board.choice)
            self.assertFalse(env.outcome[2], step)

    def test_middle_reading_only_exists_for_the_classics_and_once_per_step(self):
        env, options = scenario("plano", 3)
        env.reset(seed=3, options=options)
        reading, request = env.readings[-1], env.request()
        self.addCleanup(setattr, self.board, "choice", 0)
        self.board.start(reading, request, env.command[0])
        with self.assertRaises(RuntimeError):
            self.board.half(reading)
        self.board.choice = 1
        self.board.start(reading, request, env.command[0])
        first = self.board.half(reading)
        self.board.step -= 1  # a resposta se perdeu: repetir não anda de novo
        np.testing.assert_array_equal(first.torque, self.board.half(reading).torque)
        with self.assertRaises(RuntimeError):
            self.board.half(reading)

    def test_shown_parts_add_up_to_the_action(self):
        weight, bias = finalist(INPUTS).weights[2]
        self.addCleanup(setattr, self.board, "choice", 0)
        for choice in range(3):
            env, options = scenario("plano", 4)
            env.reset(seed=4, options=options)
            self.board.choice = choice
            reply = self.board.start(env.readings[-1], env.request(), env.command[0])
            for _ in range(200):
                reply = env.obey(self.board, reply)
                parts, common = self.board.classic(), LIMIT * reply.action[0]
                if choice == 0:
                    action = np.clip(weight @ self.board.neurons()[1] + bias, -1, 1)
                    np.testing.assert_allclose(action, reply.action, atol=1e-3)
                else:
                    total = np.clip(parts[5:9].sum(), -LIMIT, LIMIT) + parts[9] if choice == 1 else parts[8:].sum()
                    self.assertAlmostEqual(float(np.clip(total, -LIMIT, LIMIT)), common, places=6)
            self.assertEqual(np.abs(parts).max() > 0, choice > 0)

    def test_mpc_in_c_finds_the_best_plan_even_at_the_motor_limit(self):
        """O mesmo plano da busca em Python, com dupla precisão, em estados sorteados. Muitos passam do limite."""
        plan, rng, limited = controller(MPC)(ImuEnv()).base, np.random.default_rng(0), 0
        for _ in range(400):
            state = rng.normal(0, [0.05, 0.25, 0.10, 1.0])
            speeds = np.clip(rng.uniform(-0.25, 0.25) + np.cumsum(rng.normal(0, 0.01, 15)), -0.25, 0.25)
            future = np.zeros((15, 4))
            future[:, 0], future[:, 1] = np.cumsum(speeds) * 0.008, speeds
            found = (ctypes.c_float * 16)()  # o plano, e depois as voltas
            self.board.code.mpc_planeja(found, (ctypes.c_float * 4)(*state), (ctypes.c_float * 15)(*speeds))
            pull = plan.forced.T @ plan.weights.W @ (plan.free @ state - future.ravel())
            best = box_qp(plan.H, pull, plan.limit)
            np.testing.assert_allclose(found[:15], best, atol=1e-5)
            limited += np.abs(best).max() == plan.limit
        self.assertGreater(limited, 100)

    def test_nonlinear_mpc_in_c_finds_the_plan_of_the_python_one_even_at_the_motor_limit(self):
        env, rng, limited = ImuEnv(), np.random.default_rng(0), 0
        env.PEAK = PEAK / LIMIT
        python, code = controller(NMPC)(env), self.board.code
        for _ in range(300):
            now, before = (rng.normal(0, [0.05, 0.25, 0.15, 1.5]) for _ in range(2))
            speeds = np.clip(rng.uniform(-0.25, 0.25) + np.cumsum(rng.normal(0, 0.01, 15)), -0.25, 0.25)
            sent, future = rng.uniform(-0.03, 0.03, 2), np.zeros((15, 4))
            future[:, 0], future[:, 1] = np.cumsum(speeds) * 0.008 + speeds[0] * 0.004 * python.lag, speeds
            memory = ctypes.create_string_buffer(512)  # maior que Nmpc
            code.nmpc_zera(memory)
            for torque in sent:
                code.nmpc_enviou(memory, ctypes.c_float(torque))
            for state in (before, now):
                code.nmpc_observa(memory, (ctypes.c_float * 4)(*state))
            code.nmpc_planeja(memory, (ctypes.c_float * 4)(*now), ctypes.c_float(speeds[0]),
                              (ctypes.c_float * 15)(*speeds))
            python.missing, python.before, python.torques = np.zeros(2), None, np.zeros(15)
            python.sent.extend(sent)
            for state in (before, now):
                python.learn(state, [python.sent[0]])
            best = python.solve(advance(now, sent[-1], python.missing, 0.004), future)
            np.testing.assert_allclose(np.frombuffer(memory, np.float32, 15), best, atol=2e-5)
            limited += np.abs(best).max() > 0.999 * PEAK
        self.assertGreater(limited, 50)

    def test_nonlinear_mpc_learns_the_pull_of_the_ramp(self):
        """A força estimada na rampa é a da gravidade, e no plano é perto de zero."""
        self.addCleanup(setattr, self.board, "choice", 0)
        self.board.choice = CONTROLLERS.index("NMPC")
        for degrees in (0, 8):
            env, options = scenario("rampa", 0)
            scene = replace(options["scene"], size=float(degrees), robot=Body())
            env.reset(seed=0, options=dict(options, scene=scene))
            reply, forces = self.board.start(env.readings[-1], env.request(), env.command[0]), []
            for _ in range(950):
                reply = env.obey(self.board, reply)
                forces.append(inside(self.board, reply)["plano"]["falta"][0])
                self.assertFalse(env.outcome[2])
            pull = -env.model.body_mass.sum() * GRAVITY * np.sin(np.radians(degrees))
            self.assertAlmostEqual(np.mean(forces[-100:]), pull, delta=0.1 * abs(pull) + 0.05, msg=degrees)

    def test_dashboard_shows_the_plan_of_the_mpc(self):
        self.addCleanup(setattr, self.board, "choice", 0)
        self.board.choice = 3
        env, options = scenario("plano", 4)
        env.reset(seed=4, options=options)
        reply = self.board.start(env.readings[-1], env.request(), env.command[0])
        for _ in range(200):
            ahead, tilt = -env.error[0], env.read[0]
            plan = inside(self.board, reply)["plano"]
            total = np.clip(plan["torques"][0] + plan["soma"], -LIMIT, LIMIT)
            self.assertAlmostEqual(total, LIMIT * reply.action[0], places=6)
            self.assertAlmostEqual(plan["agora"][0], ahead, places=5)
            self.assertLess(abs(plan["agora"][1] - tilt), 0.05)  # conta do equilíbrio, que muda com a perna
            self.assertEqual({len(plan[name]) for name in ("torques", "posicao", "pedido", "inclinacao")}, {15})
            reply = env.obey(self.board, reply)

    def test_mirror_follows_the_board_and_tells_when_it_is_another_one(self):
        for data, same in ((self.data, True), (dict(self.data, **{"classicos_dados.h": weaker(self.data)}), False)):
            board, mirror = Local(self.data), Local(data)
            self.addCleanup(board.close)
            self.addCleanup(mirror.close)
            board.mirror = mirror
            env, options = scenario("plano", 3)
            env.reset(seed=3, options=options)
            reply = board.start(env.readings[-1], env.request(), env.command[0])
            seen = {}
            for step in range(240):
                board.choice = step // 80
                reply = env.obey(board, reply)
                self.assertEqual(mirror.last.step, reply.step)
                seen[board.choice] = seen.get(board.choice, True) and np.allclose(mirror.last.action, reply.action)
            self.assertEqual(list(seen.values()), [True, same, True])

    def test_dashboard_sees_inside_only_while_someone_decides(self):
        env, options = scenario("plano", 3)
        env.reset(seed=3, options=options)
        reply = self.board.start(env.readings[-1], env.request(), env.command[0])
        shown = inside(self.board, reply)
        self.assertEqual((len(shown["entrada"]), len(shown["memoria"]), [len(row) for row in shown["camadas"]]),
                         (296, 64, [256, 256]))
        self.assertLessEqual(max(map(abs, sum(shown["camadas"], shown["entrada"]))), 9)
        self.assertIsNone(inside(self.board, reply._replace(halt=1)))
        self.assertIsNone(inside(self.board, reply._replace(controller=None)))
        far = Wifi("127.0.0.1")
        self.addCleanup(far.close)
        self.assertIsNone(inside(far, reply))

    def test_peak_torque_is_only_for_who_was_tuned_with_it_and_ends_when_the_motor_is_hot(self):
        """Robô segurado inclinado, sem cair: o controlador força até o motor esquentar. A conta é a de real_env.py."""
        self.addCleanup(setattr, self.board, "choice", 0)
        rng = np.random.default_rng(0)
        for choice, name in enumerate(CONTROLLERS):
            top = PEAK if name in ("rede", "NMPC") else LIMIT
            env, options = scenario("plano", 3)
            env.reset(seed=3, options=options)
            still, request, asked, heat = env.readings[-1], env.request(), [], 0.0

            def leaning():
                reading = still.copy()
                reading[:6] += rng.normal(0, 1e-3, 6)  # leituras idênticas desligariam os motores
                reading[0] -= 0.3  # para trás: para a frente, a rede nem chega ao pico
                return reading

            self.board.choice = choice
            reply = self.board.start(leaning(), request, env.command[0])
            for _ in range(800):
                for tick, torque in enumerate(reply.torque):
                    if tick and choice:
                        torque = self.board.half(leaning()).torque[1]
                    hot = STEADY + (PEAK - STEADY) * np.clip((1 - heat) / 0.2, 0, 1)
                    asked.append(np.abs(torque).max())
                    self.assertLessEqual(asked[-1], min(hot, top) + 1e-5)
                    heat += (asked[-1] ** 2 / STEADY**2 - heat) * period / HEATING
                reply = self.board.advance([leaning(), leaning()], request)
                self.assertEqual(reply.halt, 0)
            if top == LIMIT:
                self.assertAlmostEqual(max(asked), LIMIT, places=6)
            else:
                self.assertGreater(max(asked), 1.2 * LIMIT)
            self.assertLess(asked[-1], 1.1 * STEADY)

    def test_unknown_controller_gets_no_answer(self):
        env, options = scenario("plano", 3)
        env.reset(seed=3, options=options)
        self.addCleanup(setattr, self.board, "choice", 0)
        self.board.choice = 9
        with self.assertRaises(TimeoutError):
            self.board.start(env.readings[-1], env.request(), env.command[0])

    def test_repeated_step_returns_the_same_answer_and_a_skipped_one_fails(self):
        env, options = scenario("plano", 3)
        env.reset(seed=3, options=options)
        reading, request = env.readings[-1], env.request()
        self.board.start(reading, request, env.command[0])
        first = self.board.advance([reading, reading], request)
        self.board.step -= 1  # como se a resposta tivesse se perdido
        again = self.board.advance([reading, reading], request)
        np.testing.assert_array_equal(first.torque, again.torque)
        np.testing.assert_array_equal(first.servo, again.servo)
        self.board.step += 1
        with self.assertRaises(RuntimeError):
            self.board.advance([reading, reading], request)

    def test_same_trial_through_the_network(self):
        """Um servidor UDP no lugar da placa, com o mesmo C atrás dele."""
        server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        server.bind(("127.0.0.1", 0))
        server.settimeout(0.2)
        stop, remote = threading.Event(), Local(self.data)

        def serve():
            while not stop.is_set():
                try:
                    message, origin = server.recvfrom(512)
                except TimeoutError:
                    continue
                remote._send(message)
                server.sendto(remote._receive(), origin)

        task = threading.Thread(target=serve)
        task.start()
        board = Wifi("127.0.0.1", server.getsockname()[1])
        try:
            self.assertEqual(trial(board, "plano", 3), trial(self.board, "plano", 3))
        finally:
            stop.set()
            task.join()
            for item in (board, remote, server):
                item.close()

    def test_simulation_goes_on_without_the_board_and_recovers(self):
        """Cabo solto: o robô cai sem controlador, a queda não conta para ninguém e a placa reassume ao voltar."""
        class Unplugged(Local):
            plugged = True

            def _send(self, message):
                if not self.plugged:
                    raise OSError("cabo solto")
                super()._send(message)

        board = Unplugged(self.data)
        self.addCleanup(board.close)
        board.choice, seen = 1, []
        drive = Drive(board, "plano", fast=True)
        self.addCleanup(drive.panel.line.close)

        def script(env, reply, *_):
            seen.append((reply.controller, env.fallen(), drive.attempt))
            missing = sum(controller is None for controller, *_ in seen)
            board.plugged = len(seen) < 100 or missing > 400
            if drive.attempt == 2 and len(seen) > 900 + missing:
                drive.stop.set()

        drive.panel = quiet(script)
        drive.run()
        self.assertIsNone(drive.error)
        alone = [fallen for controller, fallen, _ in seen if controller is None]
        self.assertGreater(len(alone), 400)
        self.assertTrue(alone[-1])
        self.assertEqual(drive.panel.falls, [0] * len(CONTROLLERS))
        self.assertEqual(seen[-1], (1, False, 2))  # o mesmo LQR, em pé, na tentativa seguinte

    def test_dashboard_commands_reach_the_pilot_and_noise_does_not(self):
        drive = Drive(self.board, fast=True)
        self.addCleanup(drive.panel.line.close)
        remote = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addCleanup(remote.close)
        for word in ("PID", "empurra", "recomeça", "qualquer coisa"):
            remote.sendto(word.encode(), drive.panel.line.getsockname())
        remote.sendto(b"\xff\xfe", drive.panel.line.getsockname())
        for word in drive.panel.commands():
            drive.heed(word)
        self.assertEqual((drive.wish.controller, drive.wish.push, drive.wish.restart), (2, PUSHES["empurra"], True))
        self.assertEqual(drive.panel.line.getsockname()[0], "127.0.0.1")

    def test_driven_robot_follows_the_pilot_and_survives_a_push(self):
        drive = Drive(self.board, "plano", fast=True)
        self.addCleanup(drive.panel.line.close)
        steps = 0

        def script(env, *_):
            nonlocal steps
            steps += 1
            drive.wish.speed, drive.wish.turn = float(steps < 300), float(200 < steps < 400) / 2
            if steps == 600:
                drive.wish.push = (2.0, 0.0)
            if steps == 1000:
                drive.stop.set()

        drive.panel = quiet(script)
        drive.run()
        self.assertIsNone(drive.error)
        now = drive.look()
        self.assertFalse(now.fell)
        self.assertGreater(np.hypot(*now.target[:2]), 0.4)
        self.assertLess(np.hypot(*(now.pose[:2] - now.target[:2])), 0.05)


if __name__ == "__main__":
    unittest.main()
