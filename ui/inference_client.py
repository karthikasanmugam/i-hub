#!/usr/bin/env python3
"""
Daksha VLA Inference Client
Generic ZMQ-based client for running inference with trained policies
"""

import argparse
import json
import time
import numpy as np
import cv2
import zmq
import msgpack
import logging
from pathlib import Path
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass
from enum import Enum

# ════════════════════════════════════════════════════════════════════════════════════
# LOGGING SETUP
# ════════════════════════════════════════════════════════════════════════════════════

logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] %(levelname)s: %(message)s'
)
logger = logging.getLogger(__name__)

# ════════════════════════════════════════════════════════════════════════════════════
# DATA STRUCTURES
# ════════════════════════════════════════════════════════════════════════════════════

class PolicyType(str, Enum):
    ACT = "act"
    DIFFUSION = "diffusion"

@dataclass
class InferenceConfig:
    """Configuration for inference client."""
    server_host: str = "localhost"
    server_port: int = 5555
    policy_type: PolicyType = PolicyType.ACT
    timeout: int = 5
    device: str = "cuda"
    batch_size: int = 1
    camera_names: List[str] = None
    verbose: bool = False

    def __post_init__(self):
        if self.camera_names is None:
            self.camera_names = [
                "left_c1", "left_c2", "wrist_c1", "wrist_c2"
            ]

# ════════════════════════════════════════════════════════════════════════════════════
# INFERENCE CLIENT
# ════════════════════════════════════════════════════════════════════════════════════

class DakshaInferenceClient:
    """Client for running inference with Daksha policies."""

    def __init__(self, config: InferenceConfig):
        """Initialize inference client."""
        self.config = config
        self.context = zmq.Context()
        self.socket = self.context.socket(zmq.REQ)
        self.socket.setsockopt(zmq.RCVTIMEO, config.timeout * 1000)
        
        endpoint = f"tcp://{config.server_host}:{config.server_port}"
        logger.info(f"Connecting to server at {endpoint}")
        self.socket.connect(endpoint)
        
        self.is_ready = False
        self._handshake()

    def _handshake(self):
        """Verify connection with server."""
        try:
            msg = {"type": "ping"}
            self.socket.send(msgpack.packb(msg))
            response = msgpack.unpackb(self.socket.recv())
            
            if response.get("status") == "ok":
                self.is_ready = True
                logger.info("✓ Server connection established")
                if self.config.verbose:
                    logger.info(f"Server info: {response.get('info', 'N/A')}")
            else:
                logger.error("❌ Server handshake failed")
        except zmq.error.Again:
            logger.error("❌ Server timeout during handshake")
            self.is_ready = False
        except Exception as e:
            logger.error(f"❌ Handshake error: {e}")
            self.is_ready = False

    def infer(
        self,
        observation: Dict[str, np.ndarray],
        return_raw: bool = False,
    ) -> Optional[np.ndarray]:
        """
        Run inference on observation.

        Args:
            observation: Dict with camera images and state tensors
                - "image_<camera_name>": np.ndarray of shape (H, W, 3), dtype uint8
                - "state": np.ndarray of shape (state_dim,), dtype float32
            return_raw: If True, return raw server response

        Returns:
            action: np.ndarray of predicted actions, shape (action_dim,)
            or full response if return_raw=True
        """
        if not self.is_ready:
            logger.error("Client not ready")
            return None

        try:
            # Prepare request
            msg = self._prepare_inference_request(observation)
            
            if self.config.verbose:
                logger.info(f"Sending inference request ({len(msg)} bytes)")
            
            # Send and receive
            self.socket.send(msgpack.packb(msg))
            response = msgpack.unpackb(self.socket.recv())
            
            if self.config.verbose:
                logger.info(f"Server response: {response.get('status', 'N/A')}")
            
            if response.get("status") == "error":
                logger.error(f"Server error: {response.get('message')}")
                return None
            
            if return_raw:
                return response
            
            # Extract action
            action = np.array(response.get("action"), dtype=np.float32)
            return action

        except zmq.error.Again:
            logger.error("Inference timeout")
            return None
        except Exception as e:
            logger.error(f"Inference error: {e}")
            return None

    def _prepare_inference_request(self, observation: Dict) -> Dict:
        """Prepare inference request message."""
        msg = {
            "type": "infer",
            "policy_type": self.config.policy_type.value,
            "observation": {},
        }
        
        # Add images
        for camera in self.config.camera_names:
            key = f"image_{camera}"
            if key in observation:
                img = observation[key]
                # Convert to bytes for efficient transfer
                msg["observation"][key] = img.tobytes()
                msg["observation"][f"{key}_shape"] = list(img.shape)
                msg["observation"][f"{key}_dtype"] = str(img.dtype)
        
        # Add state if present
        if "state" in observation:
            state = observation["state"]
            msg["observation"]["state"] = state.tolist()
        
        return msg

    def batch_infer(
        self,
        observations: List[Dict[str, np.ndarray]],
    ) -> Optional[List[np.ndarray]]:
        """Run inference on batch of observations."""
        results = []
        for obs in observations:
            action = self.infer(obs)
            if action is not None:
                results.append(action)
            else:
                logger.warning("Batch inference skipped due to error")
                return None
        return results

    def close(self):
        """Close connection."""
        if self.socket:
            self.socket.close()
        self.context.term()
        logger.info("Client closed")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

# ════════════════════════════════════════════════════════════════════════════════════
# DEMO / TESTING
# ════════════════════════════════════════════════════════════════════════════════════

def create_dummy_observation(config: InferenceConfig) -> Dict[str, np.ndarray]:
    """Create dummy observation for testing."""
    obs = {}
    
    # Create dummy images (H=480, W=640, C=3)
    for camera in config.camera_names:
        obs[f"image_{camera}"] = np.random.randint(
            0, 255, (480, 640, 3), dtype=np.uint8
        )
    
    # Create dummy state (16-dim for Daksha)
    obs["state"] = np.random.randn(16).astype(np.float32)
    
    return obs

def test_inference(args):
    """Test inference client with dummy data."""
    config = InferenceConfig(
        server_host=args.host,
        server_port=args.port,
        policy_type=PolicyType(args.policy_type),
        verbose=args.verbose,
    )
    
    logger.info(f"Testing inference with {config.policy_type.value} policy")
    
    with DakshaInferenceClient(config) as client:
        if not client.is_ready:
            logger.error("Failed to connect to server")
            return
        
        # Run multiple inference requests
        logger.info("Running inference test...")
        
        for i in range(args.num_tests):
            obs = create_dummy_observation(config)
            logger.info(f"Test {i+1}/{args.num_tests}...")
            
            action = client.infer(obs)
            if action is not None:
                logger.info(f"✓ Action shape: {action.shape}, mean: {action.mean():.4f}")
            else:
                logger.error(f"✗ Inference failed")
            
            if i < args.num_tests - 1:
                time.sleep(0.1)
        
        logger.info("✓ Inference test completed")

# ════════════════════════════════════════════════════════════════════════════════════
# CLI
# ════════════════════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="Daksha VLA Inference Client"
    )
    parser.add_argument(
        "--host",
        default="localhost",
        help="Server hostname (default: localhost)"
    )
    parser.add_argument(
        "--port",
        type=int,
        default=5555,
        help="Server port (default: 5555)"
    )
    parser.add_argument(
        "--policy-type",
        default="act",
        choices=["act", "diffusion"],
        help="Policy type (default: act)"
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="Run test inference"
    )
    parser.add_argument(
        "--num-tests",
        type=int,
        default=5,
        help="Number of test inferences (default: 5)"
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Verbose output"
    )
    
    args = parser.parse_args()
    
    if args.test:
        test_inference(args)
    else:
        # Interactive mode
        config = InferenceConfig(
            server_host=args.host,
            server_port=args.port,
            policy_type=PolicyType(args.policy_type),
            verbose=args.verbose,
        )
        
        logger.info("Starting interactive inference client")
        logger.info("Type 'quit' to exit\n")
        
        with DakshaInferenceClient(config) as client:
            if not client.is_ready:
                logger.error("Failed to connect")
                return
            
            while True:
                try:
                    cmd = input(">> ").strip().lower()
                    
                    if cmd == "quit":
                        break
                    elif cmd == "test":
                        obs = create_dummy_observation(config)
                        action = client.infer(obs)
                        if action is not None:
                            logger.info(f"Action: {action}")
                    elif cmd == "status":
                        logger.info(f"Connected to {args.host}:{args.port}")
                        logger.info(f"Policy type: {args.policy_type}")
                    elif cmd == "help":
                        print("Commands: test, status, quit, help")
                    else:
                        print("Unknown command. Type 'help' for available commands.")
                
                except KeyboardInterrupt:
                    break
                except Exception as e:
                    logger.error(f"Error: {e}")

if __name__ == "__main__":
    main()
