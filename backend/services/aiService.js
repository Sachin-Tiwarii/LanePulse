import axios from "axios";

const AI_BASE_URL = process.env.AI_SERVICE_URL || "http://127.0.0.1:8000";

const aiClient = axios.create({
    baseURL: AI_BASE_URL,
    timeout: 30000,
});

export const getRoute = async (data) => {
    const response = await aiClient.post("/route", data);
    return response.data;
};

export const analyzeTraffic = async (data) => {
    const response = await aiClient.post("/traffic/analyze", data);
    return response.data;
};

export const planSignal = async (data) => {
    const response = await aiClient.post("/signal/plan", data);
    return response.data;
};

export const startSimulation = async (data) => {
    const response = await aiClient.post("/simulation/start", data);
    return response.data;
};

export const getSimulationStatus = async (sessionId) => {
    const response = await aiClient.get(`/simulation/${sessionId}`);
    return response.data;
};

export const rerouteSimulation = async (sessionId, data = {}) => {
    const response = await aiClient.post(
        `/simulation/${sessionId}/reroute`,
        data
    );
    return response.data;
};

export const generateSignalPlan = async (sessionId, data = {}) => {
    const response = await aiClient.post(
        `/simulation/${sessionId}/signal-plan`,
        data
    );
    return response.data;
};

export const clearIntersection = async (sessionId, data = {}) => {
    const response = await aiClient.post(
        `/simulation/${sessionId}/intersection-cleared`,
        data
    );
    return response.data;
};

export const checkAIHealth = async () => {
    const response = await aiClient.get("/health");
    return response.data;
};