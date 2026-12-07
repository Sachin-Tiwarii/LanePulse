import express from "express";

import {
  startSimulation,
  getSimulationStatus,
  rerouteSimulation,
  simulationSignalPlan,
  intersectionCleared,
} from "../controllers/simulationController.js";

import {
  validateRoute,
  validateSimulationSignal,
  validateSessionId,
} from "../validators/aiValidator.js";

import authMiddleware from "../middleware/authMiddleware.js";

const router = express.Router();

router.use(authMiddleware);

router.post(
  "/start",
  validateRoute,
  startSimulation
);

router.get(
  "/:sessionId",
  validateSessionId,
  getSimulationStatus
);

router.post(
  "/:sessionId/reroute",
  validateSessionId,
  rerouteSimulation
);

router.post(
  "/:sessionId/signal-plan",
  validateSessionId,
  validateSimulationSignal,
  simulationSignalPlan
);

router.post(
  "/:sessionId/intersection-cleared",
  validateSessionId,
  intersectionCleared
);

export default router;