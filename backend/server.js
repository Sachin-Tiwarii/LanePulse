
import "dotenv/config";

import express from "express";
import cors from "cors";
import cookieParser from "cookie-parser";
import bcrypt from "bcrypt";

import connectDB from "./config/db.js";
import User from "./models/User.js";

import errorMiddleware from "./middleware/errorMiddleware.js";
import notFoundMiddleware from "./middleware/notFoundMiddleware.js";

import apiRoutes from "./routes/apiRoutes.js";

const app = express();

const allowedOrigins = (process.env.CLIENT_URL || "http://localhost:5173")
  .split(",")
  .map((origin) => origin.trim());

app.use(
  cors({
    origin: (origin, callback) => {
      if (!origin || allowedOrigins.includes(origin)) {
        return callback(null, true);
      }

      return callback(new Error(`CORS blocked origin: ${origin}`));
    },
    credentials: true,
  })
);

app.use(express.json({ limit: "2mb" }));
app.use(cookieParser());

app.get("/", (req, res) => {
  res.status(200).json({
    success: true,
    message: "Welcome to LanePulse Backend",
  });
});

app.get("/health", (req, res) => {
  res.status(200).json({
    success: true,
    service: "LanePulse Backend",
    status: "healthy",
  });
});

app.use("/api", apiRoutes);

app.use(notFoundMiddleware);
app.use(errorMiddleware);

const ensureDemoUser = async () => {
  const email = process.env.DEMO_EMAIL;
  const password = process.env.DEMO_PASSWORD;

  if (!email || !password) {
    console.warn(
      "Demo account not created. Set DEMO_EMAIL and DEMO_PASSWORD."
    );
    return;
  }

  if (password.length < 12) {
    throw new Error(
      "DEMO_PASSWORD must contain at least 12 characters."
    );
  }

  const normalizedEmail = email.trim().toLowerCase();

  const existingUser = await User.findOne({
    email: normalizedEmail,
  });

  if (existingUser) {
    if (existingUser.role !== "operator") {
      throw new Error(
        "Demo account email already exists with a non-operator role."
      );
    }

    if (existingUser.name !== "Driver-1") {
      existingUser.name = "Driver-1";
      await existingUser.save();
      console.log("Demo account name updated to Driver-1.");
    } else {
      console.log("LanePulse demo account already exists.");
    }

    return;
  }

  const hashedPassword = await bcrypt.hash(password, 12);

  await User.create({
    name: "Driver-1",
    email: normalizedEmail,
    password_hash: hashedPassword,
    role: "operator",
  });

  console.log("LanePulse demo account created successfully.");
};

const PORT = process.env.PORT || 5000;

const startServer = async () => {
  try {
    if (!process.env.MONGODB_URI) {
      throw new Error("MONGODB_URI is required.");
    }

    if (!process.env.JWT_SECRET) {
      throw new Error("JWT_SECRET is required.");
    }

    await connectDB();

    console.log("Checking LanePulse demo account...");

    await ensureDemoUser();

    app.listen(PORT, () => {
      console.log("");
      console.log("====================================");
      console.log("       LANEPULSE BACKEND STARTED");
      console.log("====================================");
      console.log(`Backend:  http://localhost:${PORT}`);
      console.log(`Health:   http://localhost:${PORT}/health`);
      console.log(`AI Health: http://localhost:${PORT}/api/ai/health`);
      console.log("====================================");
      console.log("");
    });
  } catch (error) {
    console.error("");
    console.error("====================================");
    console.error("  LANEPULSE SERVER STARTUP FAILED");
    console.error("====================================");

    console.error("Error:", error.message);

    if (error.name === "ValidationError") {
      console.error("\nMONGOOSE VALIDATION DETAILS:");

      Object.values(error.errors).forEach((item) => {
        console.error(`- ${item.path}: ${item.message}`);
      });
    }

    if (error.code === 121 && error.errInfo?.details) {
      console.error("\nMONGODB ATLAS VALIDATION DETAILS:");

      console.error(
        JSON.stringify(error.errInfo.details, null, 2)
      );
    }

    if (error.code) {
      console.error("\nMongoDB Error Code:", error.code);
    }

    console.error("====================================");

    process.exit(1);
  }
};

startServer();
