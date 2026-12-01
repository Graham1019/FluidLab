// Thin numerical test host. All device functions come from the repository HLSL.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

static void fail(NSString *message) {
    fprintf(stderr, "%s\n", message.UTF8String);
    exit(1);
}

static void complete(id<MTLCommandBuffer> cmd) {
    [cmd commit];
    [cmd waitUntilCompleted];
    if (cmd.status != MTLCommandBufferStatusCompleted) fail(cmd.error.localizedDescription ?: @"Metal command failed");
}

static void readBuffers(NSDictionary *buffers, NSDictionary *paths) {
    for (NSString *name in paths) {
        id<MTLBuffer> buffer = buffers[name];
        if (!buffer) fail(@"missing readback");
        NSData *data = [NSData dataWithBytes:buffer.contents length:buffer.length];
        if (![data writeToFile:paths[name] atomically:YES]) fail(@"unable to save GPU result");
    }
}

int main(int argc, const char **argv) {
    @autoreleasepool {
        if (argc != 2) fail(@"usage: dispatch plan.json");
        NSError *error = nil;
        NSData *planBytes = [NSData dataWithContentsOfFile:@(argv[1])];
        if (!planBytes) fail(@"missing dispatch plan");
        NSDictionary *plan = [NSJSONSerialization JSONObjectWithData:planBytes options:0 error:&error];
        if (!plan) fail(error.localizedDescription);
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        if (!device) fail(@"Metal returned no hardware device");
        id<MTLCommandQueue> queue = [device newCommandQueue];
        if (!queue) fail(@"could not create Metal command queue");
        NSMutableDictionary *pipelines = [NSMutableDictionary dictionary];
        MTLCompileOptions *options = [MTLCompileOptions new];
        if (@available(macOS 15.0, *)) options.mathMode = MTLMathModeSafe;
        for (NSString *key in plan[@"kernels"]) {
            NSString *file = plan[@"kernels"][key];
            NSString *source = [NSString stringWithContentsOfFile:file encoding:NSUTF8StringEncoding error:&error];
            if (!source) fail(error.localizedDescription);
            id<MTLLibrary> lib = [device newLibraryWithSource:source options:options error:&error];
            if (!lib) fail([NSString stringWithFormat:@"%@: %@",key,error.localizedDescription]);
            id<MTLFunction> fn = [lib newFunctionWithName:@"fluidMain"];
            if (!fn) fail([NSString stringWithFormat:@"%@: missing MSL entry",key]);
            id<MTLComputePipelineState> pipeline = [device newComputePipelineStateWithFunction:fn error:&error];
            if (!pipeline) fail(error.localizedDescription);
            pipelines[key] = pipeline;
        }

        NSMutableDictionary *buffers = [NSMutableDictionary dictionary];
        for (NSString *key in plan[@"buffers"]) {
            NSData *data = [NSData dataWithContentsOfFile:plan[@"buffers"][key]];
            if (data.length == 0) fail(@"empty input buffer");
            id<MTLBuffer> buffer = [device newBufferWithBytes:data.bytes length:data.length options:MTLResourceStorageModeShared];
            if (!buffer) fail(@"could not allocate Metal buffer");
            buffers[key] = buffer;
        }

        id<MTLCommandBuffer> cmd = nil;
        NSUInteger operationIndex = 0;
        for (NSDictionary *operation in plan[@"operations"]) {
            if (!cmd) cmd = [queue commandBuffer];
            id<MTLComputeCommandEncoder> encoder = [cmd computeCommandEncoder];
            NSString *name = operation[@"kernel"];
            encoder.label = name;
            id<MTLComputePipelineState> pipeline = pipelines[name];
            [encoder setComputePipelineState:pipeline];
            NSDictionary *bindings = operation[@"bindings"];
            for (NSString *slot in bindings) {
                id<MTLBuffer> buffer = buffers[bindings[slot]];
                if (!buffer) fail([NSString stringWithFormat:@"%@: missing %@",name,bindings[slot]]);
                [encoder setBuffer:buffer offset:0 atIndex:slot.integerValue];
            }
            NSUInteger width = [operation[@"width"] unsignedIntegerValue];
            if (width < 1 || width > pipeline.maxTotalThreadsPerThreadgroup) fail(@"invalid reflected group width");
            [encoder dispatchThreadgroups:MTLSizeMake([operation[@"groups"] unsignedIntegerValue],1,1)
                    threadsPerThreadgroup:MTLSizeMake(width,1,1)];
            // A separate encoder per ordered dispatch gives Metal tracked buffer hazards.
            [encoder endEncoding];
            operationIndex++;
            NSDictionary *snapshot = plan[@"snapshots"][[@(operationIndex) stringValue]];
            if (operationIndex % 256 == 0 || snapshot) {
                complete(cmd);
                cmd = nil;
                if (snapshot) readBuffers(buffers,snapshot);
            }
        }
        if (cmd) complete(cmd);
        readBuffers(buffers,plan[@"reads"]);
        NSDictionary *deviceInfo = @{@"device":device.name,@"registry_id":@(device.registryID),
            @"api":@"Metal", @"unified_memory":@(device.hasUnifiedMemory),
            @"command_buffer":@"completed", @"dispatches":@([plan[@"operations"] count])};
        NSData *result = [NSJSONSerialization dataWithJSONObject:deviceInfo options:0 error:&error];
        if (!result || ![result writeToFile:plan[@"device_output"] atomically:YES]) fail(@"unable to record device");
    }
    return 0;
}
