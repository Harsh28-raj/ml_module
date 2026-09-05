import cv2
import numpy as np

try:
    import torch
    import torchvision.transforms as T
    from torchvision.models import resnet50, ResNet50_Weights
    HAS_TORCHVISION = True
except ImportError:
    HAS_TORCHVISION = False

class VehicleReID:
    def __init__(self, device: str = 'auto'):
        """
        Vehicle Re-Identification Abstraction.
        Currently implements a fallback visual similarity extractor using a pretrained ResNet50.
        
        Model name: ResNet50 (ImageNet Pretrained)
        Source: torchvision.models
        Input size: 224x224
        Embedding dimension: 2048
        Preprocessing: Resize to 224x224, CenterCrop, Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])
        Similarity metric: Cosine Similarity
        Threshold: 0.75 (TBD based on evaluation)
        License: BSD (torchvision)
        Limitations: This is a general image feature extractor, NOT a true Vehicle Re-ID model trained on triplet loss. 
                     It captures semantic visual similarity but may struggle with fine-grained vehicle discrimination 
                     (e.g., distinguishing two identical white cars with different scratches).
        """
        self.device = 'cpu'
        if device.lower() in ('cuda', 'auto') and HAS_TORCHVISION:
            if torch.cuda.is_available():
                self.device = 'cuda'

        self.model_version = 'resnet50-imagenet-fallback'
        self.embedding_dim = 2048

        if HAS_TORCHVISION:
            weights = ResNet50_Weights.IMAGENET1K_V2
            self.model = resnet50(weights=weights)
            # Remove the classification head to get the 2048-dim feature vector
            self.model.fc = torch.nn.Identity()
            self.model.to(self.device)
            self.model.eval()

            self.transform = T.Compose([
                T.ToPILImage(),
                T.Resize((224, 224)),
                T.ToTensor(),
                T.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
            ])
        else:
            self.model = None

    def extract_embedding(self, vehicle_crop: np.ndarray) -> list[float]:
        """
        Extract a 1D embedding vector from a BGR vehicle crop.
        Returns a Python list of floats.
        """
        if not HAS_TORCHVISION or self.model is None:
            # Return a zero vector if torchvision is not available
            return [0.0] * self.embedding_dim

        # Convert BGR to RGB
        rgb_crop = cv2.cvtColor(vehicle_crop, cv2.COLOR_BGR2RGB)
        
        input_tensor = self.transform(rgb_crop).unsqueeze(0).to(self.device)
        
        with torch.no_grad():
            output = self.model(input_tensor)
            # Normalize the embedding for cosine similarity
            embedding = torch.nn.functional.normalize(output, p=2, dim=1)
            
        return embedding.squeeze(0).cpu().numpy().tolist()

    def compare(self, embedding_a: list[float], embedding_b: list[float]) -> float:
        """
        Compute cosine similarity between two embeddings.
        Returns a score between -1.0 and 1.0 (higher is more similar).
        """
        a = np.array(embedding_a)
        b = np.array(embedding_b)
        if np.linalg.norm(a) == 0 or np.linalg.norm(b) == 0:
            return 0.0
        return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))
